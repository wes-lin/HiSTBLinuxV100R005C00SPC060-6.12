// SPDX-License-Identifier: GPL-2.0
/*
 * histb-mbr-grow - extend an MBR partition to the end of the medium and tell
 *                  the running kernel via BLKPG.
 *
 * Why this exists
 * ---------------
 * The eMMC boot path ends its blkdevparts string with "-(rootfs)", so the
 * kernel makes the root partition span the whole device and userspace only has
 * to run resize2fs.  A TF card or USB stick written with a fixed-size raw image
 * instead carries an on-disk DOS table whose second partition stops at the end
 * of the image, leaving the rest of the medium unused.
 *
 * This helper grows that entry to the end of the medium and issues
 * BLKPG_RESIZE_PARTITION so the live block device (and therefore resize2fs)
 * sees the new size without a reboot.
 *
 * Usage: histb-mbr-grow <disk-device> <partition-number> <start-lba>
 *
 * Safety: the on-disk table is modified only when it is a valid DOS table
 * (0x55aa) and one primary entry starts at exactly <start-lba>.  On the eMMC
 * the first sectors hold the vendor fastboot image rather than a DOS table, so
 * this tool writes nothing there and exits 2.
 *
 * Exit codes:
 *   0  partition was grown / kernel informed
 *   3  entry already covers the medium (nothing to do)
 *   2  no editable DOS entry (not an MBR disk, or start LBA mismatch)
 *   1  usage or I/O error
 */
#define _GNU_SOURCE
/* 32-bit builds need 64-bit off_t so fstat() can describe media > 2 GiB. */
#define _FILE_OFFSET_BITS 64
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>
#include <linux/fs.h>
#include <linux/blkpg.h>

#define SECTOR 512u

static uint32_t rd32(const unsigned char *p)
{
	return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
	       ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void wr32(unsigned char *p, uint32_t v)
{
	p[0] = v & 0xff;
	p[1] = (v >> 8) & 0xff;
	p[2] = (v >> 16) & 0xff;
	p[3] = (v >> 24) & 0xff;
}

int main(int argc, char **argv)
{
	const char *dev;
	unsigned long long start, disk_sectors, new_count;
	unsigned char mbr[SECTOR];
	struct stat st;
	uint64_t blk_bytes = 0;
	unsigned long long bytes;
	int pno, fd, found = -1, i;
	unsigned char *entry;
	uint32_t old_count;

	if (argc != 4) {
		fprintf(stderr,
			"usage: %s <disk-device> <partition-number> <start-lba>\n",
			argv[0]);
		return 1;
	}
	dev = argv[1];
	pno = atoi(argv[2]);
	start = strtoull(argv[3], NULL, 10);

	fd = open(dev, O_RDWR | O_CLOEXEC);
	if (fd < 0) {
		perror(dev);
		return 1;
	}
	if (fstat(fd, &st) != 0) {
		perror("fstat");
		close(fd);
		return 1;
	}

	if (S_ISBLK(st.st_mode) && ioctl(fd, BLKGETSIZE64, &blk_bytes) == 0)
		bytes = blk_bytes;
	else
		bytes = (unsigned long long)st.st_size;

	disk_sectors = bytes / SECTOR;
	if (disk_sectors == 0 || start >= disk_sectors) {
		fprintf(stderr, "%s: invalid geometry (disk=%llu sectors, start=%llu)\n",
			dev, disk_sectors, start);
		close(fd);
		return 1;
	}
	new_count = disk_sectors - start;
	if (new_count > 0xFFFFFFFFULL)
		new_count = 0xFFFFFFFFULL;

	if (pread(fd, mbr, SECTOR, 0) != (ssize_t)SECTOR) {
		perror("read MBR");
		close(fd);
		return 1;
	}
	if (mbr[510] != 0x55 || mbr[511] != 0xAA) {
		fprintf(stderr, "%s: no DOS MBR signature; leaving table untouched\n", dev);
		close(fd);
		return 2;
	}

	for (i = 0; i < 4; i++) {
		unsigned char *e = mbr + 446 + i * 16;
		if (e[4] == 0)
			continue;
		if ((unsigned long long)rd32(e + 8) == start) {
			found = i;
			break;
		}
	}
	if (found < 0) {
		fprintf(stderr, "%s: no DOS entry starts at LBA %llu\n", dev, start);
		close(fd);
		return 2;
	}

	entry = mbr + 446 + found * 16;
	old_count = rd32(entry + 12);
	if ((unsigned long long)old_count < new_count) {
		wr32(entry + 12, (uint32_t)new_count);
		/* Keep the "not CHS-encoded" sentinel the image builders write. */
		entry[5] = 0xfe;
		entry[6] = 0xff;
		entry[7] = 0xff;
		if (pwrite(fd, mbr, SECTOR, 0) != (ssize_t)SECTOR) {
			perror("write MBR");
			close(fd);
			return 1;
		}
		fsync(fd);
		printf("%s: MBR entry %d grew %u -> %llu sectors\n",
		       dev, found + 1, old_count, new_count);
	} else {
		printf("%s: MBR entry %d already covers %u >= %llu sectors\n",
		       dev, found + 1, old_count, new_count);
	}

	if (S_ISBLK(st.st_mode)) {
		struct blkpg_partition part;
		struct blkpg_ioctl_arg arg;

		memset(&part, 0, sizeof(part));
		memset(&arg, 0, sizeof(arg));
		part.start = (long long)start * SECTOR;
		part.length = (long long)new_count * SECTOR;
		part.pno = pno;
		arg.op = BLKPG_RESIZE_PARTITION;
		arg.datalen = sizeof(part);
		arg.data = &part;

		if (ioctl(fd, BLKPG, &arg) < 0) {
			perror("BLKPG_RESIZE_PARTITION");
			close(fd);
			return 1;
		}
		printf("%s: kernel partition %d resized to %llu sectors\n",
		       dev, pno, new_count);
		sync();
	} else {
		printf("%s: regular file, kernel resize skipped\n", dev);
	}

	close(fd);
	return (unsigned long long)old_count < new_count ? 0 : 3;
}
