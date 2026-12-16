# IdrAgraTools

IdrAgraTools is a QGIS plugin designed to assist input preparation and output visualization for the [IdrAgra model](https://github.com/rita-tools/IdrAgra).

IdrAgraTools is developed and tested on Windows with QGIS 3.34.3 and 3.44.15. macOS support is tentative.

## Installation

Two release packages are available:

- The GitHub release includes the latest IdrAgra executables in `bin`.
- The official QGIS Plugin Repository package contains no binaries. To run a simulation with that package, download the latest IdrAgra zip, extract the executable and have the plugin point to it using **IdrAgraTools > Advanced > Specify IdrAgra executable**. The executable may be stored in any persistent location outside the QGIS plugin folder, and its location is remembered when the plugin is updated.

1. Download the `IdrAgraTools` ZIP from the [releases](https://github.com/rita-tools/IdrAgraTools/releases) page (**not** `Source code (zip)`).
2. In QGIS, open **Plugins → Manage and Install Plugins → Install from ZIP**.
3. Select the downloaded ZIP and click **Install Plugin**.
4. If necessary, enable **Idragra Tools** in the **Installed** tab.

## Producing an installable zip

Installation zips are available on the [releases](https://github.com/rita-tools/IdrAgraTools/releases) page.
Alternatively, advanced users can re-create a new zip from the source: clone the repository, apply edits to the code and, when satisfied, produce a new zip using: `Compress-Archive -Path .\* -DestinationPath ..\IdrAgraTools.zip -Force`. Note that manually zipping the repository's root produces a similar result.
To target the last committed state, and avoiding zipping untracked files: `git archive --format=zip --prefix=IdrAgraTools/ --output=IdrAgraTools.zip HEAD`

## Publishing a release

Pushing a tag such as `v1.2.0` runs the release workflow. The tag version must match `version` in `metadata.txt`. The workflow creates a GitHub package with `bin`, which gets uploaded as a GitHub release asset, and a binary-free QGIS package, which gets uploaded to the official QGIS repository.
