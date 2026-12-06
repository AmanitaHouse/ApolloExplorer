/* Session-owned launcher: start ApolloExplorerSrv NOICON asynchronously.
 *
 * AmigaDOS SystemTags with SYS_Asynch=TRUE takes ownership of SYS_Input /
 * SYS_Output and closes them when the child exits. The parent must NOT Close
 * those handles after a successful async launch (see ATestFramework
 * docs/discovery/systemtags-async-handle-ownership.md).
 *
 * Trusted Amiga code — host path never calls unrestricted EXEC.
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
	if (!nil_in || !nil_out) {
		if (nil_in)
			Close(nil_in);
		if (nil_out)
			Close(nil_out);
		puts("ATEST_APP_FAIL");
		return 10;
	}

	/* Server staged outside Shell-route staging (route refuses pre-existing
	 * RAM:atest-apollo-behav). */
	rc = SystemTags(
		"RAM:atest-ae/ApolloExplorerSrv NOICON",
		SYS_Input, nil_in,
		SYS_Output, nil_out,
		SYS_Asynch, TRUE,
		TAG_DONE);
	if (rc == -1) {
		/* Launch failed: ownership was not transferred; parent still owns. */
		Close(nil_in);
		Close(nil_out);
		puts("ATEST_APP_FAIL");
		return 10;
	}
	/* Success: handles transferred — do not Close in parent. */
	/* Allow bsdsocket bind / listen to settle before Shell-route teardown. */
	Delay(250);
	puts("ATEST_APP_OK");
	return 0;
}
