/* Shared readArguments() body for ApolloExplorerServerAmiga.c and host tests.
 * Keep behaviour identical: consume NAME/NOICON into owned state, then FreeArgs.
 */
{
	LONG result[2] = { 0, 0 };
	struct RDArgs *rdargs = NULL;
	
	//Get the string supplied at execution
	STRPTR cmdLineArgs = GetArgStr();
	if( cmdLineArgs == NULL )
	{
		dbglog( "No command line arguments found.\n" );
		return FALSE;
	}

	//Parse the command line arguments
	rdargs = (struct RDArgs *)ReadArgs(ARGS_TEMPLATE, result, NULL);
	if (rdargs == NULL)
	{
		printf( "Failed to read command line arguments.\n" );
		return FALSE;
	}

	// Consume NAME/NOICON into owned state before releasing RDArgs.
	if( result[0] )
	{
		dbglog( "Read Name [%s] from command line arguments.\n", (char*)result[ 0 ]);
		g_UseArgsName = 1;
		strcpy( g_ArgsName, (char*)result[ 0 ] );
	}
	if( (BOOL)result[1] )
	{
		dbglog( "Disabling workbench icon.\n");
		g_ShowWBIcon = 0;
	}

	FreeArgs(rdargs);
	rdargs = NULL;
	return TRUE;
}
