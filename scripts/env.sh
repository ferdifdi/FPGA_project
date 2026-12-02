# Source this file to set up the tool paths used by the Makefile.
#   source scripts/env.sh
# PYTHON must have numpy, scipy and matplotlib (see requirements.txt).
# On the NYU ECS servers the Python bundled with Vitis already has them.
export XILINX_ROOT=${XILINX_ROOT:-/eda/xilinx/2026.1}
export XILINX_HLS_INCLUDE=${XILINX_HLS_INCLUDE:-$XILINX_ROOT/Vitis/include}
_VPY=$XILINX_ROOT/Vitis/tps/lnx64/python-3.13.0
if [ -z "$PYTHON" ] && [ -x "$_VPY/bin/python3" ]; then
  export LD_LIBRARY_PATH=$_VPY/lib:$LD_LIBRARY_PATH
  export PYTHON=$_VPY/bin/python3
fi
export PATH=$XILINX_ROOT/Vitis/bin:$PATH
