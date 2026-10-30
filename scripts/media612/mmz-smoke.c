/* SPDX-License-Identifier: GPL-2.0-only */
/* On-board test: 16 KiB RAM only, no storage writes or peripheral registers. */
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>

typedef uint32_t HI_U32;
typedef uint8_t HI_U8;
#include "drv_mmz_ioctl.h"

_Static_assert(sizeof(struct mmb_info) == 64, "Requires the ARM64 MMZ ABI");

static void fail(const char *what)
{
	perror(what);
	exit(EXIT_FAILURE);
}

int main(void)
{
	struct mmb_info allocation = { .size = 16384, .align = 4096 };
	struct mmb_info query, mapping;
	volatile unsigned char *memory;
	pid_t child;
	int fd, status;
	unsigned int i;

	fd = open("/dev/mmz_userdev", O_RDWR | O_CLOEXEC);
	if (fd < 0)
		fail("open /dev/mmz_userdev");
	strcpy(allocation.mmb_name, "mmz-smoke");
	if (ioctl(fd, IOC_MMB_ALLOC, &allocation))
		fail("MMZ allocate");
	mapping = allocation;
	mapping.prot = PROT_READ | PROT_WRITE;
	mapping.flags = MAP_SHARED;
	if (ioctl(fd, IOC_MMB_USER_REMAP, &mapping))
		fail("MMZ map");
	memory = mapping.mapped;
	for (i = 0; i < allocation.size; i++) {
		if (memory[i]) {
			fprintf(stderr, "buffer was not zero at %u\n", i);
			return EXIT_FAILURE;
		}
		memory[i] = (unsigned char)(i * 17 + 3);
	}
	memset(&query, 0, sizeof(query));
	query.mapped = (HI_U8 *)memory + 123;
	if (ioctl(fd, IOC_MMB_USER_GETPHYADDR, &query))
		fail("MMZ query physical address");
	if (query.phys_addr != allocation.phys_addr + 123 || query.size != allocation.size - 123) {
		fprintf(stderr, "incorrect address or remaining size\n");
		return EXIT_FAILURE;
	}
	child = fork();
	if (child < 0)
		fail("fork");
	if (!child) {
		close(fd);
		for (i = 0; i < allocation.size; i++)
			if (memory[i] != (unsigned char)(i * 17 + 3))
				_exit(2);
		memory[0] = 0x5a;
		_exit(0);
	}
	if (waitpid(child, &status, 0) != child)
		fail("waitpid");
	if (!WIFEXITED(status) || WEXITSTATUS(status) || memory[0] != 0x5a) {
		fprintf(stderr, "fork/shared mapping check failed\n");
		return EXIT_FAILURE;
	}
	if (ioctl(fd, IOC_MMB_FREE, &allocation))
		fail("MMZ release allocation while mapped");
	close(fd);
	/* The VMA must keep this allocation alive after FREE and fd close. */
	memory[0] = 0xa5;
	if (memory[0] != 0xa5) {
		fprintf(stderr, "mapping did not survive owner release\n");
		return EXIT_FAILURE;
	}
	if (munmap((void *)memory, allocation.size))
		fail("MMZ final munmap");
	printf("PASS: MMZ phys=0x%08x, %u bytes; zeroing, mapping, query, fork and deferred release\n",
	       allocation.phys_addr, allocation.size);
	return 0;
}
