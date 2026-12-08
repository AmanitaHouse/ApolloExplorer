/* Negative control from 8984903, with parentheses around the assignment. */
#define ARGS_TEMPLATE "NAME/K,NOICON/s"
BOOL readArguments( )
{
	LONG result[2] = { 0, 0 };
	struct RDArgs *rdargs;

	//Get the string supplied at execution
	STRPTR cmdLineArgs = GetArgStr();
	if( cmdLineArgs == NULL )
	{
		dbglog( "No command line arguments found.\n" );
		return FALSE;
	}

	//Parse the command line arguments
	if ((rdargs = (struct RDArgs *)ReadArgs(ARGS_TEMPLATE, result, NULL)))
	{
		//Get the arguments we need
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
		return TRUE;
	}
	else
	{
		printf( "Failed to read command line arguments.\n" );
		return FALSE;
	}

	FreeArgs(rdargs);

	return TRUE;
}
