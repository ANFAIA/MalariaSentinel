# Layer 1 (EGM + ATDD) of docs/plans/in-process/lc_class_fractions_100m.md.
# Status: FROZEN (git tag atdd-layer1-frozen-lc-class-fractions). The provisional
# decisions P1-P7 (plan section 8) are revisable by the author; a change to this
# file after the freeze is recorded in plan section 9 and reviewed by Goldfish.
#
# Glossary (one term per concept, used the same way in every scenario):
#   artefact      the file "lc_class_fractions_100m": per-block class counts of
#                 the 100 m grid, one static file per area.
#   inventory     the area's manifest: the list of registered datasets and files.
#   entry         one dataset's record in the inventory (its files, its contract
#                 version, whether the ABM requires it).
#   contract "habitat" 5.0   the file layout and rules: integer counts 0-100 for
#                 9 classes per block, a block sums to at most 100, and the file's
#                 contract attribute is "habitat" with version "5.0".
#   valid         the file exists AND follows the "habitat" contract 5.0.
#   coastline mask  the inventory dataset "coastline_mask": the land polygons of
#                 the area, used to decide which 10 m pixels are land.
#   fully land block  a 100 m block whose 100 pixels are all land.
#   open-sea block    a 100 m block whose 100 pixels are all sea.
#   class counts  for each block, the number (0-100) of its 10 m pixels of each
#                 of the 9 land-cover classes; a fully land block sums to 100.
#   report        the summary the download stage prints: one status per artefact
#                 or dataset, each one of: downloaded, up to date, skipped (with
#                 a reason), error (with a reason).
#   static        registered once for the whole area, with no per-year entries.
#   recorded year the year attribute stored in the file (the latest requested year).
#                 A valid file may have any recorded year; the artefact is "up to date"
#                 only when its recorded year equals the latest requested year.
#   no network    the machine can open no connection to any host.
#   provider      the external land-cover service. The coastline source is the external
#                 coastline archive. Both are contacted only by download.
#   order         the ingest selection: "env", "hosts" or "all". "env" writes the daily
#                 environment file; "hosts" writes the host grid; "all" writes both.
#   dataset       one manifest key with its files (a downloadable input or an artefact).
#   dataset filter the optional list of dataset names given to the download stage;
#                 "with no dataset filter" means every dataset of the run.
#   stage         one of the three command stages: download, ingest, ABM.
#   ABM           the simulation stage that reads the inventory.
#   area          the area of interest, a grid of 100 m blocks.
#   block         a 100 m square of the area's grid.
#   water         land-cover class "water"; the nine classes are water, trees, grass,
#                 flooded vegetation, crops, shrub, built, bare, snow/ice.
#   temporary file a partly written file the download stage creates and removes.
#   provider unreachable: the land-cover service cannot be reached (error);
#   coastline source unreachable: the coastline archive cannot be reached (error).
#   skipped       not attempted, with a reason (credentials absent, or mask absent
#                 and not attempted); error means an attempt failed.
#   default coastline: the coastline mask is present in the inventory unless a
#                 scenario says it is absent.
#
# Decisions in force (provisional, see plan section 8): D1 coastline mask is a
# download output (S6, S7); D2 missing credentials skip with a report and exit 0
# (S4); D3 no automatic migration (S13, S15, S16); D4 contract stays 5.0; D5 static
# per area, averaged over years, recorded year = latest requested year (S9, S18).
Feature: The 100 m habitat artefact is produced by the download stage

  Scenario: S1 download produces and registers the habitat artefact
    Given an area of interest "accra-coastal-test" of 55 km by 55 km
    And the provider credentials for land cover are present
    And the coastline mask of the area is in the inventory
    When the download stage runs for "accra-coastal-test" for year 2024
    Then the inventory registers "lc_class_fractions_100m" as one static file of the area
    And the entry is marked as required for the ABM
    And the entry declares the "habitat" contract at version "5.0"
    And the report marks the artefact as downloaded
    And every 100 m block carries 9 class counts that are integers from 0 to 100
    And a fully land block sums to exactly 100

  Scenario Outline: S2 ingest <order> completes with no network and no provider
    Given the download stage has registered "lc_class_fractions_100m" for "accra-coastal-test"
    And the machine has no network connection
    And the machine has no provider credentials
    When the ingest stage runs for "accra-coastal-test" with the order "<order>"
    Then the ingest stage completes
    And the files written are <outputs>
    And no network access is attempted
    And no provider is contacted
    And the inventory entry for "lc_class_fractions_100m" is unchanged

    Examples:
      | order  | outputs                                          |
      | env    | the daily environment file                       |
      | hosts  | the host grid                                    |
      | all    | the daily environment file and the host grid     |

  Scenario Outline: S3 ingest <order> stops and asks for the download when the artefact was never downloaded
    Given the inventory of "accra-coastal-test" has no entry for "lc_class_fractions_100m"
    And the machine has no network connection
    When the ingest stage runs for "accra-coastal-test" with the order "<order>"
    Then the ingest stage stops with an error
    And the error names "lc_class_fractions_100m"
    And the error says to run the download stage first
    And no network access is attempted
    And the inventory gains no entry for "lc_class_fractions_100m"

    Examples:
      | order  |
      | env    |
      | hosts  |
      | all    |

  Scenario: S4 download without provider credentials skips the artefact and says why
    Given the provider credentials for land cover are absent
    When the download stage runs for "accra-coastal-test" for year 2024 with no dataset filter
    Then the report marks the artefact as skipped with reason "auth missing"
    And every other dataset of the run is still downloaded
    And the summary highlights "required for ABM: skipped"
    And the command exits with code 0
    And the inventory has no entry for "lc_class_fractions_100m"
    And no provider is contacted for the artefact

  Scenario: S5 download reports an unreachable provider and keeps what it had
    Given the provider credentials for land cover are present
    And the coastline mask of the area is in the inventory
    And the provider cannot be reached
    And the inventory of "accra-coastal-test" already holds a valid "lc_class_fractions_100m" entry and file with recorded year 2023
    When the download stage runs for "accra-coastal-test" for year 2024
    Then the report marks the artefact as error with a reason that says the provider is unreachable
    And no temporary or partial file of "lc_class_fractions_100m" is left in the area
    And the existing file is not replaced
    And the existing inventory entry is unchanged

  Scenario: S6 download obtains the coastline mask before it builds the artefact
    Given the coastline mask of "accra-coastal-test" is absent from the inventory
    And the provider credentials for land cover are present
    And the coastline source is reachable
    When the download stage runs for "accra-coastal-test" for year 2024
    Then the coastline mask is registered in the inventory
    And the report lists the coastline mask before the artefact
    And the report marks the artefact as downloaded

  Scenario: S7 download does not build the artefact when the coastline mask cannot be obtained
    Given the coastline mask of "accra-coastal-test" is absent from the inventory
    And the provider credentials for land cover are present
    And the coastline source cannot be reached
    When the download stage runs for "accra-coastal-test" for year 2024
    Then the report marks the artefact as error with a reason that says the coastline source is unreachable
    And no provider for land cover is contacted
    And no file of "lc_class_fractions_100m" exists in the area

  Scenario: S8 download reports a valid artefact as up to date and does not rebuild it
    Given the inventory of "accra-coastal-test" holds "lc_class_fractions_100m" with recorded year 2024
    And its file is valid
    When the download stage runs for "accra-coastal-test" for year 2024
    Then the report marks the artefact as up to date
    And no provider is contacted
    And the file's class counts are byte-for-byte unchanged

  Scenario: S9 several years produce one static artefact whose counts lie between the yearly counts
    Given the provider credentials for land cover are present
    And the coastline mask of the area is in the inventory
    When the download stage runs for "accra-coastal-test" for years 2024 and 2025
    Then the inventory holds one file for "lc_class_fractions_100m", not one per year
    And for every block and class, the count lies between its 2024 count and its 2025 count
    And every block sums to at most 100
    And the recorded year of the file is 2025

  Scenario: S10 open-sea blocks are empty and land blocks keep their classes
    Given the provider credentials for land cover are present
    And the coastline mask of the area is in the inventory
    And a 100 m block that lies entirely in open sea
    And a 100 m block that lies entirely on land and is covered by water in the provider data
    When the download stage runs for "accra-coastal-test" for year 2024
    Then the open-sea block has class counts that sum to 0
    And the land block has a water count of 100

  Scenario: S11 the same inputs always produce the same counts
    Given the provider credentials for land cover are present
    And the same provider data and the same coastline mask
    When the download stage runs twice for "accra-coastal-test" for year 2024 into two empty areas
    Then both files have identical class counts in every block

  Scenario Outline: S12 <stage> refuses an artefact written under another contract version
    Given the inventory entry for "lc_class_fractions_100m" declares the "habitat" contract at version "4.0"
    And its file exists
    When the <stage> runs for "accra-coastal-test"
    Then it stops with an error
    And the error names the version found "4.0" and the expected version "5.0"
    And the error says to run the download stage again

    Examples:
      | stage        |
      | ingest stage |
      | ABM          |

  Scenario Outline: S13 <stage> refuses an inventory entry that has no contract version
    Given the inventory entry for "lc_class_fractions_100m" has no contract version
    And its file exists
    When the <stage> runs for "accra-coastal-test"
    Then it stops with an error
    And the error says to run the download stage to register the artefact again
    And no provider is contacted

    Examples:
      | stage        |
      | ingest stage |
      | ABM          |

  Scenario Outline: S14 the ABM names the download stage when the artefact was never downloaded
    Given the inventory of "accra-coastal-test" has no entry for "lc_class_fractions_100m"
    And <declaration>
    When the ABM is requested for "accra-coastal-test"
    Then the ABM stops with an error
    And the error names "lc_class_fractions_100m"
    And the error says that the download stage produces it

    Examples:
      | declaration                                    |
      | no ABM declaration exists for the area         |
      | a scenario "baseline" is declared for the area |

  Scenario: S15 download re-registers a valid artefact that has no contract version
    Given the inventory entry for "lc_class_fractions_100m" has no contract version
    And its file is valid
    When the download stage runs for "accra-coastal-test" for year 2024
    Then the report marks the artefact as up to date
    And the inventory entry declares the "habitat" contract at version "5.0"
    And the file's class counts are byte-for-byte unchanged
    And no provider is contacted

  Scenario: S16 download rebuilds an artefact without contract version whose file is not valid
    Given the inventory entry for "lc_class_fractions_100m" has no contract version
    And its file exists but does not follow the "habitat" contract
    And the provider credentials for land cover are present
    And the coastline mask of the area is in the inventory
    When the download stage runs for "accra-coastal-test" for year 2024
    Then the report marks the artefact as downloaded
    And the file's class counts follow the "habitat" contract at version "5.0"
    And the inventory entry declares the "habitat" contract at version "5.0"

  Scenario: S17 ingest stops when the inventory names a file that is missing on disk
    Given the inventory entry for "lc_class_fractions_100m" exists
    And its file is missing from the area
    And the machine has no network connection
    When the ingest stage runs for "accra-coastal-test" with the order "env"
    Then the ingest stage stops with an error
    And the error names the missing file
    And no network access is attempted

  Scenario: S18 an artefact recorded for an earlier year is not up to date for a later year
    Given the inventory of "accra-coastal-test" holds "lc_class_fractions_100m" with recorded year 2024
    And its file is valid
    And the provider credentials for land cover are present
    And the coastline mask of the area is in the inventory
    When the download stage runs for "accra-coastal-test" for years 2024 and 2025
    Then the report marks the artefact as downloaded
    And the recorded year of the file is 2025
