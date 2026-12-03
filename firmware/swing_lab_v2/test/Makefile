# Host build + tests for swingcore (Xcode command line tools, clang++).
#   make            build both replay tools
#   make test       build, then run run_tests.py against every recorded swing
# -ffp-contract=off: no fused multiply-add, so the double build rounds exactly
# like the Python reference scripts.

CXX      ?= clang++
CXXFLAGS ?= -std=c++17 -O2 -Wall -Wextra -ffp-contract=off
CORE     := $(wildcard ../src/swingcore/*.cpp)
HDRS     := $(wildcard ../src/swingcore/*.h)
SENSOR   := $(wildcard ../src/sensor/*.cpp)
SHDRS    := $(wildcard ../src/sensor/*.h)
BUILD    := build

TOOLS := $(BUILD)/replay_cli_double $(BUILD)/replay_cli_float $(BUILD)/driver_test $(BUILD)/v2_cli $(BUILD)/capture_test $(BUILD)/accelcal_cli \
         $(BUILD)/store_test $(BUILD)/board_sim $(BUILD)/board_test

all: $(TOOLS)

$(BUILD)/replay_cli_double: replay_cli.cpp $(CORE) $(HDRS)
	@mkdir -p $(BUILD)
	$(CXX) $(CXXFLAGS) -DSC_REAL=double -include array -o $@ replay_cli.cpp $(CORE)

$(BUILD)/replay_cli_float: replay_cli.cpp $(CORE) $(HDRS)
	@mkdir -p $(BUILD)
	$(CXX) $(CXXFLAGS) -DSC_REAL=float -include array -o $@ replay_cli.cpp $(CORE)

$(BUILD)/driver_test: driver_test.cpp $(SENSOR) $(SHDRS) ../src/swingcore/stilltest.h
	@mkdir -p $(BUILD)
	$(CXX) $(CXXFLAGS) -o $@ driver_test.cpp $(SENSOR)

$(BUILD)/v2_cli: v2_cli.cpp $(CORE) $(HDRS)
	@mkdir -p $(BUILD)
	$(CXX) $(CXXFLAGS) -DSC_REAL=float -include array -o $@ v2_cli.cpp $(CORE)

$(BUILD)/capture_test: capture_test.cpp $(CORE) $(HDRS)
	@mkdir -p $(BUILD)
	$(CXX) $(CXXFLAGS) -DSC_REAL=float -include array -include cstring -o $@ capture_test.cpp $(CORE)

$(BUILD)/accelcal_cli: accelcal_cli.cpp $(CORE) $(HDRS)
	@mkdir -p $(BUILD)
	$(CXX) $(CXXFLAGS) -DSC_REAL=float -include array -o $@ accelcal_cli.cpp $(CORE)

$(BUILD)/store_test: store_test.cpp $(CORE) $(HDRS)
	@mkdir -p $(BUILD)
	$(CXX) $(CXXFLAGS) -DSC_REAL=float -include array -o $@ store_test.cpp $(CORE)

$(BUILD)/board_sim: board_sim.cpp $(CORE) $(HDRS)
	@mkdir -p $(BUILD)
	$(CXX) $(CXXFLAGS) -DSC_REAL=float -include array -o $@ board_sim.cpp $(CORE)

$(BUILD)/board_test: board_test.cpp $(CORE) $(HDRS) $(SENSOR) $(SHDRS)
	@mkdir -p $(BUILD)
	$(CXX) $(CXXFLAGS) -DSC_REAL=float -include array -o $@ board_test.cpp $(CORE) $(SENSOR)

test: all
	python3 run_tests.py

clean:
	rm -rf $(BUILD)

.PHONY: all test clean
