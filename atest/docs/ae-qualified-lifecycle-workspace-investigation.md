# ApolloExplorer qualified lifecycle workspace investigation

Objective: `APOLLOEXPLORER_QUALIFIED_LIFECYCLE_ACCEPTANCE`

This is an offline reassessment of retained run
`235c6bf4-6662-4051-9fd9-16d0c09b36a2`. No emulator was launched and no
target was contacted.

## Retained observations

The post-cleanup filesystem artefact
`art-filesystem-5fa166b3f648fa56` has content digest
`b4a08a5a4b0fa134d0ed1be340dda491e25238c422ad5780e8cbbb0a59ccd5be`.
It confirms that `RAM:AEFixture`, `RAM:atest-ae` and
`RAM:atest/ae-lifecycle/` were absent. `RAM:atest` was not in that owned-path
set, so this observation says nothing about whether the parent remained.

The three acquisition artefacts report:

- `RAM:atest/ae-lifecycle/`: digest
  `8acec3d1602782eddaeb7b3c9f7492efe7da5496f4e9241f59d5ad4fa823ac94`,
  `presence_status=present`.
- `RAM:atest-ae`: digest
  `8f3056c7386c41f2c0e4b34241b05e435ef51f93a93437dc192fd3917943d2c2`,
  `presence_status=error`, `error=empty_listing_ambiguous`.
- `RAM:AEFixture`: digest
  `fe32ee1886d7bb5c50ef3a60d745f96ffdf69afae3fd4f54a5470157daee3f98`,
  `presence_status=error`, `error=empty_listing_ambiguous`.

The latter two records were nevertheless treated as verified acquisitions.
They do not establish unambiguous ownership and cannot support recursive
deletion of arbitrary contents.

The post-cleanup resource artefact
`art-resources-5d63d6ab37919855` has digest
`d000c406769a7464a4faad8dbc3b079c02e3a9ac6fb98e4488787ace0225b837`.
It records 9,555,040 bytes at the application-ready baseline, 9,554,864
bytes finally, and a 176-byte deficit against the unchanged 64-byte
tolerance.

## What can and cannot be concluded

The retained evidence proves the 176-byte total at the measurement boundary
and proves absence of the three paths listed above. It does not record:

- whether `RAM:atest` existed before this application prepare;
- whether this run created and therefore owned that parent;
- whether the parent remained after cleanup; or
- a resource checkpoint immediately before and after parent removal.

ATestFramework's earlier reclamation diagnosis measured a 120-byte
`RAM:atest` parent on a different target and route. That value must not be
transferred to this run. The available evidence cannot determine whether the
parent contributed 0, 120, 176, or another amount to this run's deficit.
Likewise, source defect D3 is established by inspection but its contribution
to 176 bytes is unmeasured.

The consumer correction therefore owns a parent only after a successful
absence observation and creation, records ownership immediately, releases an
owned empty parent on every cleanup path, and fails closed when ownership or
removal cannot be established. It does not change the 64-byte requirement or
retrospectively repair the live evidence.
