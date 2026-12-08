/* Historical defective body (d6b8583): FreeArgs after early returns is unreachable. */
{
	LONG result[2] = {0,0};
	struct RDArgs * rdargs;
	
	//Get the string supplied at execution
	STRPTR cmdLineArgs = GetArgStr();
	if( cmdLineArgs != NULL )
	{
		//Parse the command line arguments
		rdargs = (struct RDArgs *)ReadArgs( ARGS_TEMPLATE, result, NULL );
		if( rdargs )
		{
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
	else
	{
		dbglog( "No command line arguments found.\n" );
	}
	
	return FALSE;
}
