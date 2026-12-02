# Build / verification / synthesis flow for the I/Q receiver IP.
#
#   source scripts/env.sh     # tool paths (Vitis 2026.1, Python with numpy/scipy/matplotlib)
#   make test                 # unit tests + system tests (C-simulation vs golden model)
#   make analysis             # uncertainty, quantisation, pattern and CPU studies -> results/
#   make hls                  # C synthesis + C/RTL co-simulation + Vivado OOC implementation
#   make all                  # everything above
#
ROOT       := $(abspath .)
PYTHON     ?= python3
XILINX_HLS_INCLUDE ?= /eda/xilinx/2026.1/Vitis/include
CXX        ?= g++
CXXFLAGS   := -O2 -std=c++17 -I$(XILINX_HLS_INCLUDE) -Wno-unknown-pragmas
B          := build
SRC        := src/iq_receiver.cpp src/iq_receiver.h src/iq_tables.h

.PHONY: all test unit system tables analysis hls hls-csynth hls-cosim hls-impl hls-report clean

all: test analysis hls

# ---------------------------------------------------------------- tables
src/iq_tables.h: model/gen_tables.py model/params.py
	$(PYTHON) model/gen_tables.py
tables: src/iq_tables.h

# ------------------------------------------------------ C-simulation tests
$(B)/tb_unit: tests/tb_unit.cpp $(SRC)
	@mkdir -p $(B)
	$(CXX) $(CXXFLAGS) -o $@ tests/tb_unit.cpp src/iq_receiver.cpp

$(B)/tb_system: tests/tb_system.cpp $(SRC)
	@mkdir -p $(B)
	$(CXX) $(CXXFLAGS) -o $@ tests/tb_system.cpp src/iq_receiver.cpp

unit: $(B)/tb_unit
	$(PYTHON) tests/gen_unit_vectors.py $(B)/vectors
	./$(B)/tb_unit $(B)/vectors | tee results/unit_tests.log

system: $(B)/tb_system
	$(PYTHON) tests/run_system_tests.py --tb $(B)/tb_system --out results

test: unit system

# ---------------------------------------------------------------- analysis
analysis:
	$(PYTHON) analysis/noise_vs_averaging.py
	$(PYTHON) analysis/bitwidth_sweep.py
	$(PYTHON) analysis/emulated_pattern.py --tb $(B)/tb_system
	$(PYTHON) analysis/cpu_baseline.py

# ------------------------------------------------------------- Vitis HLS
$(B)/hls_config.cfg: hls/hls_config.cfg.in
	@mkdir -p $(B)
	sed 's#@ROOT@#$(ROOT)#g' $< > $@

$(B)/cosim/expected.txt: tests/make_cosim_vectors.py model/iq_model.py
	$(PYTHON) tests/make_cosim_vectors.py $(B)/cosim

hls-csynth: $(B)/hls_config.cfg $(B)/cosim/expected.txt
	cd $(B) && v++ -c --mode hls --config hls_config.cfg --work_dir hls > csynth.log 2>&1
	@grep -E "Estimated Fmax|II =" $(B)/csynth.log

hls-cosim: hls-csynth
	cd $(B) && vitis-run --mode hls --cosim --config hls_config.cfg --work_dir hls > cosim.log 2>&1
	@grep -E "golden compare|C/RTL co-simulation finished|PASS|FAIL" $(B)/cosim.log | tail -5

hls-impl: hls-csynth
	cd $(B) && vitis-run --mode hls --impl --config hls_config.cfg --work_dir hls > impl.log 2>&1
	@tail -5 $(B)/impl.log

hls-report:
	$(PYTHON) scripts/collect_hls_reports.py $(B)/hls results/hls

hls: hls-csynth hls-cosim hls-impl hls-report

clean:
	rm -rf $(B)

# ---------------------------------------------------------------- website
# Static project page deployed on Vercel (see vercel.json). Preview locally:
#   make site && python3 -m http.server -d site 8000
site:
	mkdir -p site/assets && cp results/*.png site/assets/
.PHONY: site
