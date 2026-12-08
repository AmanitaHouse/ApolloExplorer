/*
 * Host-side regression for Amiga/read_arguments.inc (product implementation).
 *
 * Compiles the shared product body against stubs. Build with
 * -DTEST_DEFECTIVE_READ_ARGUMENTS to exercise the historical defective
 * fixture (must fail). No Amiga target contact.
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <stdbool.h>

typedef char *STRPTR;
typedef long LONG;
typedef int BOOL;
#ifndef TRUE
#define TRUE 1
#endif
#ifndef FALSE
#define FALSE 0
#endif

struct RDArgs {
	int magic;
	char owned_name[64];
};

static char g_ArgsName[32];
static int g_UseArgsName;
static int g_ShowWBIcon;
static int g_free_args_calls;
static int g_read_args_calls;
static const char *g_stub_cmd;
static int g_stub_fail_readargs;
static const char *g_stub_name;
static int g_stub_noicon;

#define dbglog(...) ((void)0)

STRPTR GetArgStr(void)
{
	return (STRPTR)g_stub_cmd;
}

struct RDArgs *ReadArgs(const char *template, LONG *result, void *unused)
{
	(void)template;
	(void)unused;
	g_read_args_calls++;
	if (g_stub_fail_readargs || g_stub_cmd == NULL) {
		return NULL;
	}
	struct RDArgs *rd = (struct RDArgs *)calloc(1, sizeof(*rd));
	if (rd == NULL) {
		return NULL;
	}
	rd->magic = 0x52444152;
	result[0] = 0;
	result[1] = 0;
	if (g_stub_name != NULL) {
		strncpy(rd->owned_name, g_stub_name, sizeof(rd->owned_name) - 1);
		result[0] = (LONG)(intptr_t)rd->owned_name;
	}
	if (g_stub_noicon) {
		result[1] = 1;
	}
	return rd;
}

void FreeArgs(struct RDArgs *rdargs)
{
	g_free_args_calls++;
	if (rdargs == NULL) {
		fprintf(stderr, "FreeArgs called with NULL\n");
		exit(2);
	}
	if (rdargs->magic != 0x52444152) {
		fprintf(stderr, "FreeArgs called on invalid RDArgs\n");
		exit(3);
	}
	rdargs->magic = 0;
	free(rdargs);
}

#define ARGS_TEMPLATE "NAME/K,NOICON/s"
BOOL readArguments(void)
#ifdef TEST_DEFECTIVE_READ_ARGUMENTS
#include "fixtures/read_arguments_defective.inc"
#else
#include "../read_arguments.inc"
#endif

static void reset_state(void)
{
	memset(g_ArgsName, 0, sizeof(g_ArgsName));
	g_UseArgsName = 0;
	g_ShowWBIcon = 1;
	g_free_args_calls = 0;
	g_read_args_calls = 0;
	g_stub_cmd = "";
	g_stub_fail_readargs = 0;
	g_stub_name = NULL;
	g_stub_noicon = 0;
}

static int failures;

static void expect(int cond, const char *msg)
{
	if (!cond) {
		fprintf(stderr, "FAIL: %s\n", msg);
		failures++;
	}
}

int main(void)
{
	failures = 0;

	reset_state();
	g_stub_cmd = NULL;
	expect(readArguments() == FALSE, "NULL GetArgStr returns FALSE");
	expect(g_read_args_calls == 0, "ReadArgs not called when GetArgStr is NULL");
	expect(g_free_args_calls == 0, "FreeArgs not called when GetArgStr is NULL");

	reset_state();
	g_stub_fail_readargs = 1;
	expect(readArguments() == FALSE, "ReadArgs failure returns FALSE");
	expect(g_read_args_calls == 1, "ReadArgs called once on failure path");
	expect(g_free_args_calls == 0, "FreeArgs not called after ReadArgs failure");

	reset_state();
	expect(readArguments() == TRUE, "empty args succeed");
	expect(g_free_args_calls == 1, "FreeArgs called once on empty success");
	expect(g_UseArgsName == 0, "NAME unset for empty args");
	expect(g_ShowWBIcon == 1, "NOICON unset for empty args");

	reset_state();
	g_stub_name = "ApolloExplorer";
	expect(readArguments() == TRUE, "NAME succeeds");
	expect(g_free_args_calls == 1, "FreeArgs once after NAME");
	expect(g_UseArgsName == 1, "NAME flag set");
	expect(strcmp(g_ArgsName, "ApolloExplorer") == 0, "NAME copied to owned buffer");
	expect(g_ArgsName[0] == 'A', "owned NAME buffer remains valid after FreeArgs");

	reset_state();
	g_stub_noicon = 1;
	expect(readArguments() == TRUE, "NOICON succeeds");
	expect(g_free_args_calls == 1, "FreeArgs once after NOICON");
	expect(g_ShowWBIcon == 0, "NOICON clears icon flag");
	expect(g_UseArgsName == 0, "NAME unset for NOICON-only");

	reset_state();
	g_stub_name = "Srv";
	g_stub_noicon = 1;
	expect(readArguments() == TRUE, "NAME+NOICON succeeds");
	expect(g_free_args_calls == 1, "FreeArgs once after combined args");
	expect(g_UseArgsName == 1 && strcmp(g_ArgsName, "Srv") == 0, "NAME retained");
	expect(g_ShowWBIcon == 0, "NOICON retained");

	if (failures) {
		fprintf(stderr, "%d failure(s)\n", failures);
		return 1;
	}
	puts("test_read_arguments_host: OK");
	return 0;
}
