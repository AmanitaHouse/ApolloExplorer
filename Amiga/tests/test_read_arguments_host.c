#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef char *STRPTR;
typedef intptr_t LONG; /* ReadArgs result slots must hold host pointers. */
typedef int BOOL;
#define TRUE 1
#define FALSE 0

struct RDArgs {
	char owned_name[32];
};

static char g_ArgsName[32], g_UseArgsName, g_ShowWBIcon;
static struct RDArgs g_rdargs;
static int g_rdargs_live;
static int g_free_args_calls;
static int g_read_args_calls;
static STRPTR g_stub_cmd;
static int g_stub_fail_readargs;
static const char *g_stub_name;
static int g_stub_noicon;

#define dbglog(...) ((void)0)

static STRPTR GetArgStr(void)
{
	return g_stub_cmd;
}

static struct RDArgs *ReadArgs(const char *template, LONG *result, void *rdargs)
{
	g_read_args_calls++;
	if (strcmp(template, "NAME/K,NOICON/s") != 0 || rdargs != NULL || g_rdargs_live) {
		fputs("FAIL: unexpected ReadArgs call\n", stderr);
		exit(2);
	}
	if (g_stub_fail_readargs) {
		return NULL;
	}
	g_rdargs_live = 1;
	if (g_stub_name != NULL) {
		strcpy(g_rdargs.owned_name, g_stub_name);
		result[0] = (LONG)g_rdargs.owned_name;
	}
	result[1] = g_stub_noicon;
	return &g_rdargs;
}

static void FreeArgs(struct RDArgs *rdargs)
{
	if (rdargs != &g_rdargs || !g_rdargs_live) {
		fputs("FAIL: FreeArgs did not receive a live ReadArgs handle\n", stderr);
		exit(2);
	}
	g_free_args_calls++;
	g_rdargs_live = 0;
	/* Invalidate the borrowed NAME while keeping premature release observable. */
	memset(rdargs->owned_name, 0, sizeof(rdargs->owned_name));
}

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
	g_rdargs_live = 0;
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

static int missed_releases;

static void expect_success(const char *label, const char *name, int noicon)
{
	reset_state();
	g_stub_name = name;
	g_stub_noicon = noicon;
	expect(readArguments() == TRUE, label);
	expect(g_read_args_calls == 1, "ReadArgs called exactly once on success");
	expect(g_UseArgsName == (name != NULL), "NAME flag");
	expect(strcmp(g_ArgsName, name != NULL ? name : "") == 0, "owned NAME after return");
	expect(g_ShowWBIcon == !noicon, "NOICON flag");
	if (g_free_args_calls != 1) {
		fprintf(stderr, "FAIL: %s: expected one FreeArgs call, got %d\n",
		        label, g_free_args_calls);
		missed_releases++;
	}
}

int main(void)
{
	/* No command line string. */
	reset_state();
	g_stub_cmd = NULL;
	expect(readArguments() == FALSE, "NULL GetArgStr returns FALSE");
	expect(g_read_args_calls == 0, "ReadArgs not called when GetArgStr is NULL");
	expect(g_free_args_calls == 0, "FreeArgs not called when GetArgStr is NULL");

	/* ReadArgs failure. */
	reset_state();
	g_stub_fail_readargs = 1;
	expect(readArguments() == FALSE, "ReadArgs failure returns FALSE");
	expect(g_read_args_calls == 1, "ReadArgs called once on failure path");
	expect(g_free_args_calls == 0, "FreeArgs not called after ReadArgs failure");

	expect_success("empty arguments", NULL, 0);
	expect_success("NAME", "ApolloExplorer", 0);
	expect_success("NOICON", NULL, 1);
	expect_success("NAME + NOICON", "Srv", 1);

	if (failures || missed_releases) {
		/* Only the historical defect gets the negative control's exit status. */
		return !failures && missed_releases == 4 ? 1 : 2;
	}
	puts("test_read_arguments_host: OK");
	return 0;
}
