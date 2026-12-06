/* Session-owned launcher: start ApolloExplorerSrv NOICON asynchronously, then
 * emit the confined-app oracle token so Shell-route can complete.
 * Runs as trusted Amiga code — host path never calls unrestricted EXEC.
 */
#include <proto/dos.h>
#include <proto/exec.h>
#include <dos/dostags.h>
#include <stdio.h>

int main(void)
{
	BPTR nil_in;
	BPTR nil_out;
	LONG rc;

	nil_in = Open("NIL:", MODE_OLDFILE);
	nil_out = Open("NIL:", MODE_OLDFILE);
	/* Server staged outside Shell-route staging (route refuses pre-existing
	 * RAM:atest-apollo-behav). */
	rc = SystemTags(
		"RAM:atest-ae/ApolloExplorerSrv NOICON",
		SYS_Input, nil_in,
		SYS_Output, nil_out,
		SYS_Asynch, TRUE,
		TAG_DONE);
	if (nil_in)
		Close(nil_in);
	if (nil_out)
		Close(nil_out);
	if (rc == -1) {
		puts("ATEST_APP_FAIL");
		return 10;
	}
	/* Allow bsdsocket bind / listen to settle before Shell-route teardown. */
	Delay(150);
	puts("ATEST_APP_OK");
	return 0;
}
