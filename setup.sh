#!/usr/bin/env bash
# Fetch SuperMarioBros-C, apply this project's engine patch and build it.
# Run from an MSYS2 UCRT64 shell (or via setup.bat on Windows).
set -e
cd "$(dirname "$0")"

git submodule update --init

# Apply the patch once (skip if it is already in place)
if git -C SuperMarioBros-C apply --check ../patches/smbc-agent.patch 2>/dev/null; then
    git -C SuperMarioBros-C apply ../patches/smbc-agent.patch
    echo "Applied patches/smbc-agent.patch"
else
    echo "Patch already applied (or the submodule was changed); building as is"
fi

cmake -S SuperMarioBros-C -B SuperMarioBros-C/build -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build SuperMarioBros-C/build

# Put the runtime DLLs next to the executables so they also run outside MSYS2
cd SuperMarioBros-C/build
ldd smbc.exe | awk '/ucrt64/ {print $3}' | xargs -I{} cp {} .
echo
echo "Built SuperMarioBros-C/build/smbc.exe and smbc_agent.dll."
echo "Copy your ROM here as: SuperMarioBros-C/build/Super Mario Bros. (JU) (PRG0) [!].nes"
