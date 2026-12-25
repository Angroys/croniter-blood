#!/bin/sh
# Builds croniter_blood/_core.dylib from src/. BLOOD is the Blood 0.0.23 compiler.
set -e
cd "$(dirname "$0")/src"
export BLOOD_DB="${BLOOD_DB:-$PWD/../db}"
"${BLOOD:-blood}" build . --emit cdylib --emit-header "$BLOOD_DB/cronblood.h" -o ../croniter_blood/_core.dylib
