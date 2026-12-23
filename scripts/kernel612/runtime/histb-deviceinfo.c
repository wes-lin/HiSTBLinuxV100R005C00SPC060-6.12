/*
 * histb-deviceinfo - read and update the HiSilicon eMMC deviceinfo record.
 *
 * The deviceinfo partition (p7, 4 MiB) starts with a 512 KiB buffer filled
 * with 0xFF and six consecutive NUL-terminated fields, matching the SDK
 * mkdeviceinfo tool:
 *
 *   MAC (12 hex digits) / SN (%08x) / MAGICNUM=deviceinfo /
 *   LENGTH=%08x / OUI=%08x / HW=%08x
 *
 * LENGTH is the number of bytes from the start of the buffer through the
 * terminating NUL of the HW field.
 *
 * Writes are read-modify-write over the first 512 KiB only. Bytes beyond the
 * record are left untouched, so the factory 4 MiB partition keeps its 0xFF
 * padding and no erase/discard is ever issued.
 */
#define _GNU_SOURCE

#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <net/if.h>
#include <net/if_arp.h>
#include <netinet/in.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>
#include <linux/fs.h>

#define REGION_SIZE (512u * 1024u)
#define DEFAULT_PATH "/dev/mmcblk0p7"
#define MAGIC_FIELD "MAGICNUM=deviceinfo"

struct DeviceInfo {
    char mac[13]; /* 12 uppercase hex digits, no separators */
    uint32_t sn;
    uint32_t oui;
    uint32_t hw;
    uint32_t length;
    size_t fields_end;
};

static const char *progname = "histb-deviceinfo";

static void fail(const char *message)
{
    fprintf(stderr, "%s: %s\n", progname, message);
    exit(1);
}

static void fail_errno(const char *path)
{
    fprintf(stderr, "%s: %s: %s\n", progname, path, strerror(errno));
    exit(1);
}

static void usage(FILE *stream)
{
    fprintf(stream,
            "Usage: %s [--device PATH | --image PATH] COMMAND [ARGS]\n"
            "\n"
            "Commands:\n"
            "  get mac                 print MAC as AA:BB:CC:DD:EE:FF\n"
            "  get all                 print all fields\n"
            "  get MAC|SN|OUI|HW       print one field\n"
            "  setFIELD VALUE          set MAC, SN, OUI or HW\n"
            "  import FILE|-           load a KEY=VALUE text file (MAC/SN/OUI/HW)\n"
            "  export [FILE|-]         write a KEY=VALUE text file\n"
            "  validate                verify magic, length, fields and MAC\n"
            "  apply-mac IFACE         program the verified MAC on a network interface\n"
            "\n"
            "The default device is %s (the 4 MiB deviceinfo partition).\n",
            progname, DEFAULT_PATH);
}

static int hex_value(int c)
{
    if (c >= '0' && c <= '9') {
        return c - '0';
    }
    if (c >= 'a' && c <= 'f') {
        return c - 'a' + 10;
    }
    if (c >= 'A' && c <= 'F') {
        return c - 'A' + 10;
    }
    return -1;
}

static int normalize_mac(const char *value, char out[13])
{
    size_t length = strlen(value);
    size_t i;
    char *cursor = out;

    if (length == 17) {
        for (i = 0; i < length; i++) {
            if (i % 3 == 2) {
                if (value[i] != ':') {
                    return -1;
                }
            } else if (hex_value((unsigned char)value[i]) < 0) {
                return -1;
            }
        }
        for (i = 0; i < length; i++) {
            if (i % 3 != 2) {
                *cursor++ = (char)toupper((unsigned char)value[i]);
            }
        }
        *cursor = '\0';
        return 0;
    }
    if (length == 12) {
        for (i = 0; i < length; i++) {
            if (hex_value((unsigned char)value[i]) < 0) {
                return -1;
            }
        }
        for (i = 0; i < length; i++) {
            *cursor++ = (char)toupper((unsigned char)value[i]);
        }
        *cursor = '\0';
        return 0;
    }
    return -1;
}

static int mac_is_usable(const char mac[13])
{
    int first_octet;

    if (strcmp(mac, "FFFFFFFFFFFF") == 0 || strcmp(mac, "000000000000") == 0) {
        return 0;
    }
    first_octet = (hex_value((unsigned char)mac[0]) << 4) | hex_value((unsigned char)mac[1]);
    if (first_octet & 0x01) {
        return 0; /* multicast/broadcast */
    }
    return 1;
}

static void format_mac_colon(const char mac[13], char out[18])
{
    snprintf(out, 18, "%c%c:%c%c:%c%c:%c%c:%c%c:%c%c",
             mac[0], mac[1], mac[2], mac[3], mac[4], mac[5],
             mac[6], mac[7], mac[8], mac[9], mac[10], mac[11]);
}

static int parse_hex32(const char *text, uint32_t *result)
{
    size_t length;
    size_t i;
    uint32_t value = 0;

    if (text[0] == '0' && (text[1] == 'x' || text[1] == 'X')) {
        text += 2;
    }
    length = strlen(text);
    if (length == 0 || length > 8) {
        return -1;
    }
    for (i = 0; i < length; i++) {
        int digit = hex_value((unsigned char)text[i]);
        if (digit < 0) {
            return -1;
        }
        value = (value << 4) | (uint32_t)digit;
    }
    *result = value;
    return 0;
}

static int next_field(const uint8_t *buffer, size_t size, size_t *offset,
                      char *out, size_t out_size)
{
    const uint8_t *start = buffer + *offset;
    const uint8_t *end;
    size_t length;

    if (*offset >= size) {
        return -1;
    }
    end = memchr(start, '\0', size - *offset);
    if (end == NULL) {
        return -1;
    }
    length = (size_t)(end - start);
    if (length + 1 > out_size) {
        return -1;
    }
    memcpy(out, start, length);
    out[length] = '\0';
    *offset += length + 1;
    return 0;
}

static int parse_image(const uint8_t *buffer, size_t size, struct DeviceInfo *info)
{
    char field[64];
    size_t offset = 0;
    uint32_t declared;

    if (size < REGION_SIZE) {
        return -1;
    }
    if (next_field(buffer, size, &offset, field, sizeof(field)) != 0 ||
        normalize_mac(field, info->mac) != 0) {
        return -1;
    }
    if (next_field(buffer, size, &offset, field, sizeof(field)) != 0 ||
        parse_hex32(field, &info->sn) != 0) {
        return -1;
    }
    if (next_field(buffer, size, &offset, field, sizeof(field)) != 0 ||
        strcmp(field, MAGIC_FIELD) != 0) {
        return -1;
    }
    if (next_field(buffer, size, &offset, field, sizeof(field)) != 0 ||
        strncmp(field, "LENGTH=", 7) != 0 ||
        parse_hex32(field + 7, &declared) != 0) {
        return -1;
    }
    if (next_field(buffer, size, &offset, field, sizeof(field)) != 0 ||
        strncmp(field, "OUI=", 4) != 0 ||
        parse_hex32(field + 4, &info->oui) != 0) {
        return -1;
    }
    if (next_field(buffer, size, &offset, field, sizeof(field)) != 0 ||
        strncmp(field, "HW=", 3) != 0 ||
        parse_hex32(field + 3, &info->hw) != 0) {
        return -1;
    }
    if (declared > REGION_SIZE || declared < offset) {
        return -1;
    }
    info->length = declared;
    info->fields_end = offset;
    return 0;
}

static size_t encode_fields(uint8_t *region, const struct DeviceInfo *info)
{
    size_t position = 0;
    size_t length_offset;

    memset(region, 0xFF, REGION_SIZE);
    snprintf((char *)region + position, REGION_SIZE - position, "%s", info->mac);
    position += strlen(info->mac) + 1;
    snprintf((char *)region + position, REGION_SIZE - position, "%08" PRIx32, info->sn);
    position += 9;
    snprintf((char *)region + position, REGION_SIZE - position, "%s", MAGIC_FIELD);
    position += strlen(MAGIC_FIELD) + 1;
    length_offset = position;
    snprintf((char *)region + position, REGION_SIZE - position, "LENGTH=12345678");
    position += 16;
    snprintf((char *)region + position, REGION_SIZE - position, "OUI=%08" PRIx32, info->oui);
    position += 13;
    snprintf((char *)region + position, REGION_SIZE - position, "HW=%08" PRIx32, info->hw);
    position += 12;
    snprintf((char *)region + length_offset, REGION_SIZE - length_offset,
             "LENGTH=%08" PRIx32, (uint32_t)position);
    return position;
}

static ssize_t pread_full(int fd, void *buffer, size_t count, off_t offset)
{
    size_t done = 0;

    while (done < count) {
        ssize_t got = pread(fd, (uint8_t *)buffer + done, count - done,
                            offset + (off_t)done);
        if (got < 0) {
            if (errno == EINTR) {
                continue;
            }
            return -1;
        }
        if (got == 0) {
            errno = EIO;
            return -1;
        }
        done += (size_t)got;
    }
    return (ssize_t)done;
}

static int pwrite_full(int fd, const void *buffer, size_t count, off_t offset)
{
    size_t done = 0;

    while (done < count) {
        ssize_t put = pwrite(fd, (const uint8_t *)buffer + done, count - done,
                             offset + (off_t)done);
        if (put < 0) {
            if (errno == EINTR) {
                continue;
            }
            return -1;
        }
        done += (size_t)put;
    }
    return 0;
}

static void require_region_size(int fd, const char *path)
{
    struct stat status;
    uint64_t size;

    if (fstat(fd, &status) != 0) {
        fail_errno(path);
    }
    if (S_ISBLK(status.st_mode)) {
        if (ioctl(fd, BLKGETSIZE64, &size) != 0) {
            fail_errno(path);
        }
    } else if (S_ISREG(status.st_mode)) {
        if (status.st_size < 0) {
            fail_errno(path);
        }
        size = (uint64_t)status.st_size;
    } else {
        fprintf(stderr, "%s: %s: not a block device or regular file\n", progname, path);
        exit(1);
    }
    if (size < REGION_SIZE) {
        fprintf(stderr, "%s: %s: deviceinfo region is smaller than 512 KiB\n",
                progname, path);
        exit(1);
    }
}

static uint8_t *load_region(const char *path, struct DeviceInfo *info)
{
    int fd = open(path, O_RDONLY);
    uint8_t *buffer;

    if (fd < 0) {
        fail_errno(path);
    }
    require_region_size(fd, path);
    buffer = malloc(REGION_SIZE);
    if (buffer == NULL) {
        close(fd);
        fail("out of memory");
    }
    if (pread_full(fd, buffer, REGION_SIZE, 0) < 0) {
        close(fd);
        free(buffer);
        fail_errno(path);
    }
    close(fd);
    if (parse_image(buffer, REGION_SIZE, info) != 0) {
        free(buffer);
        fprintf(stderr, "%s: %s: invalid deviceinfo image\n", progname, path);
        exit(1);
    }
    return buffer;
}

static void update_region(const char *path, const struct DeviceInfo *updated)
{
    int fd = open(path, O_RDWR);
    uint8_t *existing;
    uint8_t *fresh;
    struct DeviceInfo previous;
    size_t new_length;

    if (fd < 0) {
        fail_errno(path);
    }
    require_region_size(fd, path);
    existing = malloc(REGION_SIZE);
    fresh = malloc(REGION_SIZE);
    if (existing == NULL || fresh == NULL) {
        close(fd);
        fail("out of memory");
    }
    if (pread_full(fd, existing, REGION_SIZE, 0) < 0) {
        close(fd);
        fail_errno(path);
    }
    if (parse_image(existing, REGION_SIZE, &previous) != 0) {
        close(fd);
        fprintf(stderr, "%s: %s: invalid deviceinfo image\n", progname, path);
        exit(1);
    }
    new_length = encode_fields(fresh, updated);
    memcpy(existing, fresh, new_length);
    if (previous.length > new_length) {
        memset(existing + new_length, 0xFF, previous.length - new_length);
    }
    if (pwrite_full(fd, existing, REGION_SIZE, 0) != 0) {
        close(fd);
        fail_errno(path);
    }
    if (fsync(fd) != 0) {
        close(fd);
        fail_errno(path);
    }
    close(fd);
    free(existing);
    free(fresh);
}

static void trim(char *text)
{
    char *start = text;
    size_t length;

    while (*start != '\0' && isspace((unsigned char)*start)) {
        start++;
    }
    if (start != text) {
        memmove(text, start, strlen(start) + 1);
    }
    length = strlen(text);
    while (length > 0 && isspace((unsigned char)text[length - 1])) {
        text[--length] = '\0';
    }
}

static void parse_text_file(const char *path, struct DeviceInfo *info)
{
    FILE *stream;
    char *line = NULL;
    size_t capacity = 0;
    ssize_t length;
    unsigned int number = 0;
    int seen_mac = 0;
    int seen_sn = 0;
    int seen_oui = 0;
    int seen_hw = 0;
    struct DeviceInfo result;

    memset(&result, 0, sizeof(result));
    if (strcmp(path, "-") == 0) {
        stream = stdin;
    } else {
        stream = fopen(path, "r");
        if (stream == NULL) {
            fail_errno(path);
        }
    }
    while ((length = getline(&line, &capacity, stream)) >= 0) {
        char *equals;
        char *key;
        char *value;
        char *cursor;

        number++;
        if (length > 0 && line[length - 1] == '\n') {
            line[length - 1] = '\0';
        }
        trim(line);
        if (line[0] == '\0' || line[0] == '#') {
            continue;
        }
        equals = strchr(line, '=');
        if (equals == NULL) {
            fprintf(stderr, "%s: %s:%u: expected KEY=VALUE\n", progname, path, number);
            exit(1);
        }
        *equals = '\0';
        key = line;
        value = equals + 1;
        trim(key);
        trim(value);
        for (cursor = key; *cursor != '\0'; cursor++) {
            *cursor = (char)toupper((unsigned char)*cursor);
        }
        if (strcmp(key, "MAC") == 0) {
            if (seen_mac || normalize_mac(value, result.mac) != 0 || !mac_is_usable(result.mac)) {
                fprintf(stderr, "%s: %s:%u: invalid or duplicate MAC\n", progname, path, number);
                exit(1);
            }
            seen_mac = 1;
        } else if (strcmp(key, "SN") == 0) {
            if (seen_sn || parse_hex32(value, &result.sn) != 0) {
                fprintf(stderr, "%s: %s:%u: invalid or duplicate SN\n", progname, path, number);
                exit(1);
            }
            seen_sn = 1;
        } else if (strcmp(key, "OUI") == 0) {
            if (seen_oui || parse_hex32(value, &result.oui) != 0) {
                fprintf(stderr, "%s: %s:%u: invalid or duplicate OUI\n", progname, path, number);
                exit(1);
            }
            seen_oui = 1;
        } else if (strcmp(key, "HW") == 0) {
            if (seen_hw || parse_hex32(value, &result.hw) != 0) {
                fprintf(stderr, "%s: %s:%u: invalid or duplicate HW\n", progname, path, number);
                exit(1);
            }
            seen_hw = 1;
        } else {
            fprintf(stderr, "%s: %s:%u: unknown key %s\n", progname, path, number, key);
            exit(1);
        }
    }
    free(line);
    if (stream != stdin) {
        fclose(stream);
    }
    if (!(seen_mac && seen_sn && seen_oui && seen_hw)) {
        fprintf(stderr, "%s: %s: missing keys (MAC/SN/OUI/HW are all required)\n",
                progname, path);
        exit(1);
    }
    *info = result;
}

static uint32_t command_get(const char *path, const char *name)
{
    struct DeviceInfo info;
    uint8_t *buffer = load_region(path, &info);
    char formatted[18];

    free(buffer);
    if (strcmp(name, "mac") == 0) {
        if (!mac_is_usable(info.mac)) {
            fail("MAC is placeholder, zero or multicast and cannot be reported");
        }
        format_mac_colon(info.mac, formatted);
        printf("%s\n", formatted);
    } else if (strcmp(name, "all") == 0) {
        format_mac_colon(info.mac, formatted);
        printf("MAC=%s\n", formatted);
        printf("SN=%08" PRIx32 "\n", info.sn);
        printf("OUI=%08" PRIx32 "\n", info.oui);
        printf("HW=%08" PRIx32 "\n", info.hw);
        printf("MAGICNUM=deviceinfo\n");
        printf("LENGTH=0x%08" PRIx32 "\n", info.length);
    } else if (strcmp(name, "sn") == 0) {
        printf("%08" PRIx32 "\n", info.sn);
    } else if (strcmp(name, "oui") == 0) {
        printf("%08" PRIx32 "\n", info.oui);
    } else if (strcmp(name, "hw") == 0) {
        printf("%08" PRIx32 "\n", info.hw);
    } else {
        fprintf(stderr, "%s: unknown field: %s\n", progname, name);
        exit(2);
    }
    return 0;
}

static void command_set(const char *path, const char *field, const char *value)
{
    struct DeviceInfo info;
    uint8_t *buffer = load_region(path, &info);
    uint32_t number;

    free(buffer);
    if (strcmp(field, "MAC") == 0) {
        if (normalize_mac(value, info.mac) != 0 || !mac_is_usable(info.mac)) {
            fail("invalid MAC address");
        }
    } else if (strcmp(field, "SN") == 0) {
        if (parse_hex32(value, &number) != 0) {
            fail("SN must be 1-8 hex digits");
        }
        info.sn = number;
    } else if (strcmp(field, "OUI") == 0) {
        if (parse_hex32(value, &number) != 0) {
            fail("OUI must be 1-8 hex digits");
        }
        info.oui = number;
    } else if (strcmp(field, "HW") == 0) {
        if (parse_hex32(value, &number) != 0) {
            fail("HW must be 1-8 hex digits");
        }
        info.hw = number;
    } else {
        fprintf(stderr, "%s: unknown field: %s\n", progname, field);
        exit(2);
    }
    update_region(path, &info);
}

static void command_export(const char *path, const char *destination)
{
    struct DeviceInfo info;
    uint8_t *buffer = load_region(path, &info);
    char formatted[18];
    FILE *stream;

    free(buffer);
    if (destination == NULL || strcmp(destination, "-") == 0) {
        stream = stdout;
    } else {
        stream = fopen(destination, "w");
        if (stream == NULL) {
            fail_errno(destination);
        }
    }
    format_mac_colon(info.mac, formatted);
    fprintf(stream, "MAC=%s\n", formatted);
    fprintf(stream, "SN=%08" PRIx32 "\n", info.sn);
    fprintf(stream, "OUI=%08" PRIx32 "\n", info.oui);
    fprintf(stream, "HW=%08" PRIx32 "\n", info.hw);
    if (stream != stdout) {
        fclose(stream);
    }
}

static void command_validate(const char *path)
{
    struct DeviceInfo info;
    uint8_t *buffer = load_region(path, &info);
    char formatted[18];

    free(buffer);
    if (!mac_is_usable(info.mac)) {
        fail("MAC is placeholder, zero or multicast");
    }
    format_mac_colon(info.mac, formatted);
    printf("valid: MAC=%s SN=%08" PRIx32 " OUI=%08" PRIx32 " HW=%08" PRIx32
           " LENGTH=0x%08" PRIx32 "\n",
           formatted, info.sn, info.oui, info.hw, info.length);
}

static void command_apply_mac(const char *path, const char *interface)
{
    struct DeviceInfo info;
    uint8_t *buffer = load_region(path, &info);
    struct ifreq request;
    int socket_fd;
    uint8_t octets[6];
    int index;

    free(buffer);
    if (!mac_is_usable(info.mac)) {
        fail("MAC is placeholder, zero or multicast");
    }
    for (index = 0; index < 6; index++) {
        octets[index] = (uint8_t)((hex_value((unsigned char)info.mac[index * 2]) << 4) |
                                  hex_value((unsigned char)info.mac[index * 2 + 1]));
    }
    if (strlen(interface) >= IFNAMSIZ) {
        fail("interface name is too long");
    }
    socket_fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (socket_fd < 0) {
        fail_errno("socket");
    }
    memset(&request, 0, sizeof(request));
    snprintf(request.ifr_name, IFNAMSIZ, "%s", interface);
    request.ifr_hwaddr.sa_family = ARPHRD_ETHER;
    memcpy(request.ifr_hwaddr.sa_data, octets, sizeof(octets));
    if (ioctl(socket_fd, SIOCSIFHWADDR, &request) != 0) {
        close(socket_fd);
        fail_errno(interface);
    }
    close(socket_fd);
}

int main(int argc, char **argv)
{
    const char *path = DEFAULT_PATH;
    const char *command;
    int index = 1;

    if (argc > 0 && argv[0] != NULL) {
        progname = argv[0];
    }
    while (index < argc && argv[index][0] == '-' && argv[index][1] != '\0' &&
           strcmp(argv[index], "-") != 0) {
        if (strcmp(argv[index], "--device") == 0 || strcmp(argv[index], "--image") == 0) {
            if (index + 1 >= argc) {
                usage(stderr);
                return 2;
            }
            path = argv[index + 1];
            index += 2;
        } else if (strcmp(argv[index], "-h") == 0 || strcmp(argv[index], "--help") == 0) {
            usage(stdout);
            return 0;
        } else {
            fprintf(stderr, "%s: unknown option: %s\n", progname, argv[index]);
            usage(stderr);
            return 2;
        }
    }
    if (index >= argc) {
        usage(stderr);
        return 2;
    }
    command = argv[index++];

    if (strcmp(command, "get") == 0) {
        if (index + 1 != argc) {
            usage(stderr);
            return 2;
        }
        return (int)command_get(path, argv[index]);
    }
    if (strcmp(command, "set") == 0) {
        if (index + 2 != argc) {
            usage(stderr);
            return 2;
        }
        command_set(path, argv[index], argv[index + 1]);
        return 0;
    }
    if (strcmp(command, "import") == 0) {
        struct DeviceInfo info;
        if (index + 1 != argc) {
            usage(stderr);
            return 2;
        }
        parse_text_file(argv[index], &info);
        update_region(path, &info);
        return 0;
    }
    if (strcmp(command, "export") == 0) {
        if (index + 1 < argc) {
            usage(stderr);
            return 2;
        }
        command_export(path, index < argc ? argv[index] : NULL);
        return 0;
    }
    if (strcmp(command, "validate") == 0) {
        if (index != argc) {
            usage(stderr);
            return 2;
        }
        command_validate(path);
        return 0;
    }
    if (strcmp(command, "apply-mac") == 0) {
        if (index + 1 != argc) {
            usage(stderr);
            return 2;
        }
        command_apply_mac(path, argv[index]);
        return 0;
    }
    fprintf(stderr, "%s: unknown command: %s\n", progname, command);
    usage(stderr);
    return 2;
}
