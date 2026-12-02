// System testbench for the complete IP (top function iq_receiver).
//
//   tb_system <stim.bin> <out.txt> <phase_inc> <log2m> <settle> <num_points>
//
// stim.bin : little-endian int16 pairs {ch0, ch1}, one pair per ADC clock
// out.txt  : one 32-bit output word per line (decimal), followed by a line
//            with the TLAST positions check result
//
// The Python harness (tests/run_system_tests.py) creates the stimulus,
// runs this program and compares the words with the bit-exact golden model.
// The same file is used as the C/RTL co-simulation testbench (see hls/).
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <vector>
#include "../src/iq_receiver.h"

int main(int argc, char** argv) {
    const char* stim = argc > 1 ? argv[1] : "build/cosim/stim.bin";
    const char* outp = argc > 2 ? argv[2] : "build/cosim/out.txt";
    unsigned long inc = argc > 3 ? std::strtoul(argv[3], 0, 0) : 0x18000000UL;
    int log2m = argc > 4 ? std::atoi(argv[4]) : 2;
    int settle = argc > 5 ? std::atoi(argv[5]) : 20;
    int npts = argc > 6 ? std::atoi(argv[6]) : 2;

    FILE* f = std::fopen(stim, "rb");
    if (!f) { std::printf("cannot open %s\n", stim); return 2; }
    std::vector<int16_t> buf;
    int16_t tmp[4096];
    size_t got;
    while ((got = std::fread(tmp, sizeof(int16_t), 4096, f)) > 0)
        buf.insert(buf.end(), tmp, tmp + got);
    std::fclose(f);

    long need = (long)(settle + (1L << log2m)) * DECIM_TOTAL * npts;
    if ((long)buf.size() / 2 < need) {
        std::printf("stimulus too short: %ld < %ld samples\n", (long)buf.size() / 2, need);
        return 2;
    }

    hls::stream<axis32_t> s_in, s_out;
    for (long i = 0; i < need; i++) {
        axis32_t b;
        b.data.range(15, 0) = ap_int<16>(buf[2 * i]);
        b.data.range(31, 16) = ap_int<16>(buf[2 * i + 1]);
        b.keep = -1; b.strb = -1; b.last = (i == need - 1);
        s_in.write(b);
    }

    iq_receiver(s_in, s_out, inc, log2m, settle, npts);

    FILE* o = std::fopen(outp, "w");
    if (!o) { std::printf("cannot open %s\n", outp); return 2; }
    int bad_last = 0;
    long n = 0;
    while (!s_out.empty()) {
        axis32_t b = s_out.read();
        std::fprintf(o, "%lu\n", (unsigned long)b.data.to_uint());
        if ((int)b.last != ((n % 4) == 3)) bad_last++;
        n++;
    }
    std::fclose(o);
    int ok = (n == 4L * npts) && bad_last == 0 && s_in.empty();
    std::printf("tb_system: %ld words (expected %d), TLAST errors %d, input left %d -> %s\n",
                n, 4 * npts, bad_last, (int)!s_in.empty(), ok ? "OK" : "ERROR");

    // Optional bit-exact check against golden-model words (used by co-sim)
    const char* expp = argc > 7 ? argv[7] : 0;
    if (expp) {
        FILE* e = std::fopen(expp, "r");
        FILE* g = std::fopen(outp, "r");
        if (!e || !g) { std::printf("cannot open expected/output file\n"); return 2; }
        unsigned long a, b;
        long cnt = 0, mism = 0;
        while (std::fscanf(e, "%lu", &a) == 1) {
            if (std::fscanf(g, "%lu", &b) != 1 || a != b) mism++;
            cnt++;
        }
        std::fclose(e); std::fclose(g);
        std::printf("tb_system: golden compare %ld words, %ld mismatches -> %s\n",
                    cnt, mism, mism ? "FAIL" : "PASS");
        if (mism || cnt != 4L * npts) ok = 0;
    }
    return ok ? 0 : 1;
}
