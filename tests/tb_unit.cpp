// Unit testbench: runs every sub-module of the receiver on its own and
// compares it bit-for-bit with vectors from the Python golden model
// (tests/gen_unit_vectors.py).
//
//   tb_unit <vector_dir>
//
// Exit code 0 only if every module matches exactly.
#include <cstdio>
#include <fstream>
#include <string>
#include <vector>
#include "../src/iq_receiver.h"

typedef std::vector<long long> vec;

static vec load(const std::string& path) {
    std::ifstream f(path.c_str());
    if (!f) { std::printf("cannot open %s\n", path.c_str()); std::exit(2); }
    vec v; long long x;
    while (f >> x) v.push_back(x);
    return v;
}

static int report(const char* name, long mism, long total) {
    std::printf("  %-10s %8ld values checked, %ld mismatches -> %s\n",
                name, total, mism, mism ? "FAIL" : "PASS");
    return mism ? 1 : 0;
}

int main(int argc, char** argv) {
    std::string d = argc > 1 ? argv[1] : "build/vectors";
    vec cfg = load(d + "/cfg.txt");
    ap_uint<32> inc = cfg[0];
    int settle = cfg[1], log2m = cfg[2], npts = cfg[3];
    long L = cfg[4];
    int fails = 0;
    std::printf("Unit tests (settle=%d, log2m=%d, points=%d, %ld samples/point)\n",
                settle, log2m, npts, L);

    // ---------------------------------------------------------------- NCO
    {
        vec e = load(d + "/nco.txt");
        hls::stream<nco_tok_t> out;
        nco(out, inc, npts, settle, log2m);
        long mism = 0, n = 0;
        for (long i = 0; i < L * npts; i++, n += 2) {
            nco_tok_t t = out.read();
            if (t.cos != e[2 * i] || t.sin != e[2 * i + 1]) mism++;
        }
        if (!out.empty()) mism++;
        fails += report("nco", mism, n);
    }
    // -------------------------------------------------------------- mixer
    {
        vec xin = load(d + "/mixer_in.txt"), e = load(d + "/mixer_out.txt");
        vec ec = load(d + "/mixer_clip.txt"), lo = load(d + "/nco.txt");
        hls::stream<axis32_t> adc;
        hls::stream<nco_tok_t> los;
        hls::stream<mix_tok_t> out;
        hls::stream<ap_uint<2> > clip;
        for (long i = 0; i < L * npts; i++) {
            axis32_t b;
            b.data.range(15, 0) = ap_int<16>(xin[2 * i]);
            b.data.range(31, 16) = ap_int<16>(xin[2 * i + 1]);
            b.keep = -1; b.strb = -1; b.last = 0;
            adc.write(b);
            nco_tok_t t; t.cos = lo[2 * i]; t.sin = lo[2 * i + 1];
            los.write(t);
        }
        mixer(adc, los, out, clip, npts, settle, log2m);
        long mism = 0, n = 0;
        for (long i = 0; i < L * npts; i++) {
            mix_tok_t m = out.read();
            for (int l = 0; l < 4; l++, n++)
                if (m.v[l] != e[4 * i + l]) mism++;
        }
        for (int p = 0; p < npts; p++, n++)
            if (clip.read() != ec[p]) mism++;
        fails += report("mixer", mism, n);
    }
    // ---------------------------------------------------------------- CIC
    {
        vec in = load(d + "/cic_in.txt"), e = load(d + "/cic_out.txt");
        hls::stream<mix_tok_t> s_in;
        hls::stream<cic_tok_t> out;
        for (long i = 0; i < L * npts; i++) {
            mix_tok_t m;
            for (int l = 0; l < 4; l++) m.v[l] = in[4 * i + l];
            s_in.write(m);
        }
        cic_decim(s_in, out, npts, settle, log2m);
        long mism = 0, n = 0, nout = (long)e.size() / 4;
        for (long i = 0; i < nout; i++) {
            cic_tok_t c = out.read();
            for (int l = 0; l < 4; l++, n++)
                if (c.v[l] != e[4 * i + l]) mism++;
        }
        if (!out.empty()) mism++;
        fails += report("cic", mism, n);
    }
    // ---------------------------------------------------------------- FIR
    {
        vec in = load(d + "/fir_in.txt"), e = load(d + "/fir_out.txt");
        vec es = load(d + "/fir_sat.txt");
        hls::stream<cic_tok_t> s_in;
        hls::stream<fir_tok_t> out;
        hls::stream<ap_uint<1> > sat;
        for (size_t i = 0; i < in.size() / 4; i++) {
            cic_tok_t c;
            for (int l = 0; l < 4; l++) c.v[l] = in[4 * i + l];
            s_in.write(c);
        }
        fir_comp(s_in, out, sat, npts, settle, log2m);
        long mism = 0, n = 0;
        for (size_t i = 0; i < e.size() / 4; i++) {
            fir_tok_t y = out.read();
            for (int l = 0; l < 4; l++, n++)
                if (y.v[l] != e[4 * i + l]) mism++;
        }
        for (int p = 0; p < npts; p++, n++)
            if (sat.read() != es[p]) mism++;
        fails += report("fir", mism, n);
    }
    // ----------------------------------------------------------- averager
    {
        std::ifstream f((d + "/avg_in.txt").c_str());
        vec e = load(d + "/avg_out.txt");
        long mism = 0, n = 0;
        int lg, cnt, row = 0;
        while (f >> lg >> cnt) {
            hls::stream<fir_tok_t> s_in;
            hls::stream<avg_tok_t> out;
            for (int i = 0; i < cnt; i++) {
                fir_tok_t y; long long v;
                for (int l = 0; l < 4; l++) { f >> v; y.v[l] = v; }
                s_in.write(y);
            }
            averager(s_in, out, 1, settle, lg);
            avg_tok_t a = out.read();
            for (int l = 0; l < 4; l++, n++)
                if (a.v[l] != e[4 * row + l]) mism++;
            row++;
        }
        fails += report("averager", mism, n);
    }
    // ------------------------------------------------------------- CORDIC
    {
        vec e = load(d + "/cordic.txt");
        long mism = 0, n = 0;
        for (size_t i = 0; i < e.size() / 4; i++) {
            ap_uint<32> mag; ap_int<16> ph;
            cordic_vec(y_t(e[4 * i]), y_t(e[4 * i + 1]), mag, ph);
            n += 2;
            if (mag != (unsigned long long)e[4 * i + 2]) mism++;
            if (ph != e[4 * i + 3]) mism++;
        }
        fails += report("cordic", mism, n);
    }
    std::printf("%s\n", fails ? "UNIT TESTS FAILED" : "ALL UNIT TESTS PASSED");
    return fails ? 1 : 0;
}
