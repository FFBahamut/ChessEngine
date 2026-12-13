CXX := clang++
BASE_CXXFLAGS := -std=c++17 -Wall -Wextra -Werror -MMD -MP -Isrc

SRCS := $(wildcard src/*.cpp)
OBJS_REL := $(patsubst src/%.cpp,build/obj/%.o,$(SRCS))
OBJS_DBG := $(patsubst src/%.cpp,build-debug/obj/%.o,$(SRCS))
OBJS_ASN := $(patsubst src/%.cpp,build-asan/obj/%.o,$(SRCS))

DEPS := $(OBJS_REL:.o=.d) $(OBJS_DBG:.o=.d) $(OBJS_ASN:.o=.d)

.PHONY: all debug asan clean distclean

all: build/engine

debug: build-debug/engine

asan: build-asan/engine

build/engine: $(OBJS_REL)
	@mkdir -p $(dir $@)
	$(CXX) $(BASE_CXXFLAGS) -O3 -o $@ $^

build-debug/engine: $(OBJS_DBG)
	@mkdir -p $(dir $@)
	$(CXX) $(BASE_CXXFLAGS) -O0 -g -o $@ $^

build-asan/engine: $(OBJS_ASN)
	@mkdir -p $(dir $@)
	$(CXX) $(BASE_CXXFLAGS) -O1 -g -fno-omit-frame-pointer -fsanitize=address,undefined -o $@ $^

build/obj/%.o: src/%.cpp
	@mkdir -p $(dir $@)
	$(CXX) $(BASE_CXXFLAGS) -O3 -c $< -o $@

build-debug/obj/%.o: src/%.cpp
	@mkdir -p $(dir $@)
	$(CXX) $(BASE_CXXFLAGS) -O0 -g -c $< -o $@

build-asan/obj/%.o: src/%.cpp
	@mkdir -p $(dir $@)
	$(CXX) $(BASE_CXXFLAGS) -O1 -g -fno-omit-frame-pointer -fsanitize=address,undefined -c $< -o $@

clean:
	rm -rf build-debug build-asan build/obj build/engine.dSYM
	find . -name '*.o' -delete
	find . -name '*.d' -delete
	find . -name '*.dSYM' -exec rm -rf {} +

distclean:
	rm -rf build build-debug build-asan build-baselines
	find . -name '*.o' -delete
	find . -name '*.d' -delete
	find . -name '*.dSYM' -exec rm -rf {} +

-include $(DEPS)
