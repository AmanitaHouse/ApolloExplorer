# ApolloCrossDev Makefile for ApolloExplorer
# 17-2-2026
# Willem Drijver

PWD = $(shell pwd)
DIR = $(notdir $(shell pwd))
APOLLO_V4_HOST = "${AMIGAHOST}:Ram Disk/"

PREFIX = $(HOME)/ApolloCrossDev/Compilers/GCC-6.50-Dev
TARGET 	= m68k-amigaos

C_COMPILER	= $(PREFIX)/bin/m68k-amigaos-gcc

C_LIB		= -noixemul
C_INCL_CLB	= $(PREFIX)/$(TARGET)/libnix/include
C_INCL_SYS	= $(PREFIX)/$(TARGET)/sys-include
C_INCL_NDK  = $(PREFIX)/$(TARGET)/ndk32-include/Include_H
C_INCL_ALL 	= -I. -I$(C_INCL_CLB) -I$(C_INCL_SYS) -I$(C_INCL_NDK)

C_OPTIONS 	= -O2 -m68040 -m68881 -ffast-math -fomit-frame-pointer 
C_FLAGS = $(C_LIB) $(C_OPTIONS) $(C_INCL_ALL)

ApolloExplorerServer		= ApolloExplorerSrv
ApolloExplorerServer_SRC	= ApolloExplorerServerAmiga.c \
							AEClientThread.c \
							AEDiscoveryThread.c \
							AEUtil.c \
							protocol.c \
							DeletePath.c \
							DirectoryList.c \
							SendFile.c \
							ReceiveFile.c \
							MakeDir.c \
							VolumeList.c

ApolloExplorerTool			= ApolloExplorerTool
ApolloExplorerTool_SRC 		= ApolloExplorerTool.c

${ApolloExplorerServer}: ${ApolloExplorerServer_SRC} read_arguments.inc
	@$(C_COMPILER) ${C_FLAGS} -I.. ${ApolloExplorerServer_SRC} -lamiga -o ${ApolloExplorerServer}
	
${ApolloExplorerTool}:
	$(C_COMPILER) ${C_FLAGS} ${ApolloExplorerTool_SRC} -lamiga -o ${ApolloExplorerTool}
	
all: clean ${ApolloExplorerServer} ${ApolloExplorerTool}
	
# Host-side FreeArgs regression (stubs; does not contact an Amiga target).
HOSTCC ?= cc
HOSTCFLAGS ?= -O2 -Wall -Wextra

tests/test_read_arguments_host: tests/test_read_arguments_host.c read_arguments.inc
	$(HOSTCC) $(HOSTCFLAGS) -o $@ $<

tests/test_read_arguments_defective: tests/test_read_arguments_host.c tests/fixtures/read_arguments_defective.inc
	$(HOSTCC) $(HOSTCFLAGS) -DTEST_DEFECTIVE_READ_ARGUMENTS -o $@ $<

.PHONY: host-test-read-arguments
host-test-read-arguments: tests/test_read_arguments_host tests/test_read_arguments_defective
	./tests/test_read_arguments_host
	@status=0; ./tests/test_read_arguments_defective || status=$$?; \
		if [ "$$status" -ne 1 ]; then \
			echo "Unexpected defective fixture exit: $$status (expected 1)" >&2; exit 1; \
		fi; echo "Defective fixture failed as expected (exit 1)"

clean:
	rm -f ${ApolloExplorerServer} ${ApolloExplorerTool} tests/test_read_arguments_host tests/test_read_arguments_defective

