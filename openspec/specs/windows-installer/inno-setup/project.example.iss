; Compile this file, not setup.iss. This fixture installs text only.
#define DemoOnly
#define ProjectType "demo"
#define EntryId "OpenSpec-Inno-Demo-bd728cea"
#define EntryName "OpenSpec Inno Demo"
#define EntryVersion "0.0.1"
#define TargetArch "x64"
#define PayloadSource AddBackslash(SourcePath) + "project.example.iss"

; For a real project see README.md. Replace the demo definitions, pin the
; payload digest independently and supply project checks before this include.
#include "setup.iss"
