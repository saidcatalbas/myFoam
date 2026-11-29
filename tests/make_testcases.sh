#!/bin/bash
# Creates reference test cases in ~/myFoam/testcases (run inside WSL)
source /usr/lib/openfoam/openfoam2606/etc/bashrc
set -e
ROOT=$HOME/myFoam/testcases
mkdir -p $ROOT
cd $ROOT

# 1) pitzDaily (ascii) with fieldMinMax to capture log format
rm -rf pitzDaily && cp -r $FOAM_TUTORIALS/incompressible/simpleFoam/pitzDaily .
cd pitzDaily
foamDictionary system/controlDict -entry endTime -set 30 > /dev/null
foamDictionary system/controlDict -entry writeInterval -set 10 > /dev/null
foamDictionary system/controlDict -entry functions -set '{ minMaxDiag { type fieldMinMax; libs (fieldFunctionObjects); fields (U p); location true; mode magnitude; log true; writeControl timeStep; writeInterval 1; } }' > /dev/null
blockMesh > log.blockMesh 2>&1
checkMesh > log.checkMesh 2>&1 || true
simpleFoam > log.simpleFoam 2>&1
cd ..

# 2) pitzDaily binary + compressed
rm -rf pitzDailyBin && cp -r pitzDaily pitzDailyBin
cd pitzDailyBin
rm -rf 10 20 30 constant/polyMesh
foamDictionary system/controlDict -entry writeFormat -set binary > /dev/null
foamDictionary system/controlDict -entry writeCompression -set on > /dev/null
blockMesh > log.blockMesh 2>&1
simpleFoam > log.simpleFoam 2>&1
cd ..
echo DONE
ls $ROOT/pitzDaily $ROOT/pitzDailyBin $ROOT/pitzDailyBin/constant/polyMesh $ROOT/pitzDailyBin/30
