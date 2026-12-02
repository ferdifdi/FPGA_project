// Two-channel digital I/Q (lock-in) receiver -- HLS implementation.
//
//   s_axis_adc --> mixer <-- nco
//                    |  \__ clip flags ______________________________
//                    v                                               \
//                cic_decim --> fir_comp --> averager --> cordic_stage --> packer --> m_axis_result
//                                  \__ saturation flags ___________________/
//
// Every arrow is an hls::stream FIFO; all processes run concurrently inside
// one DATAFLOW region. The bit-exact reference is model/iq_model.py:run_fixed.
#include "iq_receiver.h"
#include "iq_tables.h"

// Number of ADC samples per measurement point: (settle + 2^log2m) * 128
static ap_uint<32> point_samples(ap_uint<16> settle, ap_uint<5> log2m) {
#pragma HLS INLINE
    return (ap_uint<32>(settle) + (ap_uint<32>(1) << log2m)) * DECIM_TOTAL;
}

// ======================================================================
// M2  NCO: 32-bit phase accumulator + 4096 x 16-bit sine/cosine ROM
// ======================================================================
void nco(hls::stream<nco_tok_t>& out, ap_uint<32> phase_inc, RUN_ARGS) {
    const ap_uint<32> per_point = point_samples(settle, log2m);
    ap_uint<32> phase = 0;
NCO_POINT:
    for (ap_uint<16> p = 0; p < num_points; p++) {
#pragma HLS LOOP_TRIPCOUNT min=1 max=1 avg=1
    NCO_SAMPLE:
        for (ap_uint<32> t = 0; t < per_point; t++) {
#pragma HLS PIPELINE II=1
#pragma HLS LOOP_TRIPCOUNT min=8192 max=8192 avg=8192
            ap_uint<LUT_ADDR_BITS> addr = phase >> (32 - LUT_ADDR_BITS);
            ap_uint<LUT_ADDR_BITS> addr_c = addr + (1 << (LUT_ADDR_BITS - 2));  // +90 deg
            nco_tok_t tok;
            tok.sin = SINE_LUT[addr];
            tok.cos = SINE_LUT[addr_c];
            out.write(tok);
            phase += phase_inc;
        }
    }
}

// ======================================================================
// M3  Mixer: I = round(x*cos / 2^10), Q = round(-x*sin / 2^10), 2 channels
// ======================================================================
void mixer(hls::stream<axis32_t>& adc, hls::stream<nco_tok_t>& lo,
           hls::stream<mix_tok_t>& out, hls::stream<ap_uint<2> >& clip_flags,
           RUN_ARGS) {
    // One flat loop over the whole run (no pipeline drain between points),
    // so the ADC stream is accepted every clock for the entire run.
    const ap_uint<32> per_point = point_samples(settle, log2m);
    const ap_uint<48> total = ap_uint<48>(per_point) * num_points;
    ap_uint<32> t = 0;
    ap_uint<2> clip = 0;
MIX_SAMPLE:
    for (ap_uint<48> g = 0; g < total; g++) {
#pragma HLS PIPELINE II=1
#pragma HLS LOOP_TRIPCOUNT min=8192 max=8192 avg=8192
        axis32_t beat = adc.read();
        nco_tok_t c = lo.read();
        adc_t x[2];
        x[0] = beat.data.range(15, 0);
        x[1] = beat.data.range(31, 16);
        mix_tok_t m;
        ap_uint<2> clip_now = clip;
    MIX_CH:
        for (int ch = 0; ch < 2; ch++) {
#pragma HLS UNROLL
            if (x[ch] == adc_t(32767) || x[ch] == adc_t(-32768)) clip_now[ch] = 1;
            ap_int<33> pi = x[ch] * c.cos;
            ap_int<33> pq = -(x[ch] * c.sin);
            m.v[2 * ch]     = (pi + (1 << (MIX_SHIFT - 1))) >> MIX_SHIFT;
            m.v[2 * ch + 1] = (pq + (1 << (MIX_SHIFT - 1))) >> MIX_SHIFT;
        }
        out.write(m);
        if (t == per_point - 1) {          // end of a measurement point
            clip_flags.write(clip_now);
            clip = 0;
            t = 0;
        } else {
            clip = clip_now;
            t++;
        }
    }
}

// ======================================================================
// M4  CIC decimator: N=4, R=64, 46-bit registers, 4 lanes in parallel.
//     Integrators are pipelined (stage k adds stage k-1's previous value)
//     so each clock only has one 46-bit adder in every carry path.
// ======================================================================
void cic_decim(hls::stream<mix_tok_t>& in, hls::stream<cic_tok_t>& out, RUN_ARGS) {
    const ap_uint<32> per_point = point_samples(settle, log2m);
CIC_POINT:
    for (ap_uint<16> p = 0; p < num_points; p++) {
#pragma HLS LOOP_TRIPCOUNT min=1 max=1 avg=1
        cic_reg_t integ[4][CIC_N];
        cic_reg_t comb_d[4][CIC_N];
#pragma HLS ARRAY_PARTITION variable=integ complete dim=0
#pragma HLS ARRAY_PARTITION variable=comb_d complete dim=0
    CIC_RESET:
        for (int l = 0; l < 4; l++) {
#pragma HLS UNROLL
            for (int k = 0; k < CIC_N; k++) {
#pragma HLS UNROLL
                integ[l][k] = 0;
                comb_d[l][k] = 0;
            }
        }
        ap_uint<6> phase = 0;
    CIC_SAMPLE:
        for (ap_uint<32> t = 0; t < per_point; t++) {
#pragma HLS PIPELINE II=1
#pragma HLS LOOP_TRIPCOUNT min=8192 max=8192 avg=8192
            mix_tok_t m = in.read();
            cic_tok_t o;
        CIC_LANE:
            for (int l = 0; l < 4; l++) {
#pragma HLS UNROLL
                // integrators (all use last cycle's values)
                cic_reg_t n0 = integ[l][0] + cic_reg_t(m.v[l]);
                cic_reg_t n1 = integ[l][1] + integ[l][0];
                cic_reg_t n2 = integ[l][2] + integ[l][1];
                cic_reg_t n3 = integ[l][3] + integ[l][2];
                integ[l][0] = n0; integ[l][1] = n1; integ[l][2] = n2; integ[l][3] = n3;
                // combs at the decimated rate
                cic_reg_t c = n3;
                if (phase == CIC_R - 1) {
                    for (int k = 0; k < CIC_N; k++) {
#pragma HLS UNROLL
                        cic_reg_t d = c - comb_d[l][k];
                        comb_d[l][k] = c;
                        c = d;
                    }
                }
                ap_int<CIC_REG_BITS + 1> r = ap_int<CIC_REG_BITS + 1>(c) + (1 << (CIC_OUT_SHIFT - 1));
                o.v[l] = r >> CIC_OUT_SHIFT;
            }
            if (phase == CIC_R - 1) out.write(o);
            phase++;
        }
    }
}

// ======================================================================
// M5  FIR compensation: 32 taps, decimate by 2, 4 lanes.
//     A new output is needed only every 128 clocks, so one MAC per lane is
//     time-shared over the 32 taps (4 DSP multipliers instead of 128).
// ======================================================================
void fir_comp(hls::stream<cic_tok_t>& in, hls::stream<fir_tok_t>& out,
              hls::stream<ap_uint<1> >& sat_flags, RUN_ARGS) {
    const ap_uint<17> per_point = ap_uint<17>(settle) + (ap_uint<17>(1) << log2m);
    const fir_t FIR_MAX = (1 << (FIR_OUT_BITS - 1)) - 1;
    const fir_t FIR_MIN = -(1 << (FIR_OUT_BITS - 1));
FIR_POINT:
    for (ap_uint<16> p = 0; p < num_points; p++) {
#pragma HLS LOOP_TRIPCOUNT min=1 max=1 avg=1
        cic_t dl[4][FIR_TAPS];   // dl[l][k] = z[n-k]
#pragma HLS ARRAY_PARTITION variable=dl complete dim=0
    FIR_RESET:
        for (int k = 0; k < FIR_TAPS; k++) {
#pragma HLS UNROLL
            for (int l = 0; l < 4; l++) {
#pragma HLS UNROLL
                dl[l][k] = 0;
            }
        }
        ap_uint<1> sat = 0;
    FIR_OUTPUT:
        for (ap_uint<17> j = 0; j < per_point; j++) {
#pragma HLS LOOP_TRIPCOUNT min=64 max=64 avg=64
        FIR_SHIFT_IN:
            for (int s = 0; s < 2; s++) {
#pragma HLS PIPELINE II=1
                cic_tok_t z = in.read();
                for (int l = 0; l < 4; l++) {
#pragma HLS UNROLL
                    for (int k = FIR_TAPS - 1; k > 0; k--) {
#pragma HLS UNROLL
                        dl[l][k] = dl[l][k - 1];
                    }
                    dl[l][0] = z.v[l];
                }
            }
            acc_t acc[4] = {0, 0, 0, 0};
#pragma HLS ARRAY_PARTITION variable=acc complete
        FIR_MAC:
            for (int k = 0; k < FIR_TAPS; k++) {
#pragma HLS PIPELINE II=1
                coef_t h = FIR_COEF[k];
                for (int l = 0; l < 4; l++) {
#pragma HLS UNROLL
                    acc[l] += h * dl[l][k];
                }
            }
            fir_tok_t y;
            for (int l = 0; l < 4; l++) {
#pragma HLS UNROLL
                acc_t r = (acc[l] + (1 << (FIR_COEF_FRAC - 1))) >> FIR_COEF_FRAC;
                if (r > FIR_MAX)      { y.v[l] = FIR_MAX; sat = 1; }
                else if (r < FIR_MIN) { y.v[l] = FIR_MIN; sat = 1; }
                else                  { y.v[l] = r; }
            }
            out.write(y);
        }
        sat_flags.write(sat);
    }
}

// ======================================================================
// M6  Coherent averager: drop `settle` samples, sum the next M = 2^log2m,
//     Y = round(sum * 2^8 / M)  (8 extra fractional bits are kept because
//     averaging lowers the noise below the FIR output LSB)
// ======================================================================
void averager(hls::stream<fir_tok_t>& in, hls::stream<avg_tok_t>& out, RUN_ARGS) {
    const ap_uint<17> per_point = ap_uint<17>(settle) + (ap_uint<17>(1) << log2m);
AVG_POINT:
    for (ap_uint<16> p = 0; p < num_points; p++) {
#pragma HLS LOOP_TRIPCOUNT min=1 max=1 avg=1
        acc_t acc[4] = {0, 0, 0, 0};
#pragma HLS ARRAY_PARTITION variable=acc complete
    AVG_SAMPLE:
        for (ap_uint<17> j = 0; j < per_point; j++) {
#pragma HLS PIPELINE II=1
#pragma HLS LOOP_TRIPCOUNT min=64 max=64 avg=64
            fir_tok_t y = in.read();
            if (j >= settle) {
                for (int l = 0; l < 4; l++) {
#pragma HLS UNROLL
                    acc[l] += y.v[l];
                }
            }
        }
        avg_tok_t o;
        for (int l = 0; l < 4; l++) {
#pragma HLS UNROLL
            if (log2m <= AVG_FRAC) {
                o.v[l] = acc[l] << (AVG_FRAC - log2m);
            } else {
                ap_uint<5> s = log2m - AVG_FRAC;
                o.v[l] = (acc[l] + (acc_t(1) << (s - 1))) >> s;
            }
        }
        out.write(o);
    }
}

// ======================================================================
// M7  CORDIC (vectoring): magnitude and phase of (xi + j*yi)
//     mag   : unsigned, same scale as the input (gain 1/K corrected)
//     phase : signed Q1.15 in units of pi
// ======================================================================
void cordic_vec(y_t xi, y_t yi, ap_uint<32>& mag, ap_int<16>& phase) {
    cordic_t x = cordic_t(xi) << CORDIC_GUARD;
    cordic_t y = cordic_t(yi) << CORDIC_GUARD;
    ap_int<32> z = 0;
    if (x < 0) {                       // pre-rotate by pi
        x = -x;
        y = -y;
        z = ap_int<32>(0x80000000);    // binary angle of +/- pi
    }
CORDIC_ITER:
    for (int i = 0; i < CORDIC_ITERS; i++) {
#pragma HLS PIPELINE off
        cordic_t xs = x >> i;
        cordic_t ys = y >> i;
        if (y >= 0) { x = x + ys; y = y - xs; z = z + CORDIC_ATAN[i]; }
        else        { x = x - ys; y = y + xs; z = z - CORDIC_ATAN[i]; }
    }
    ap_int<58> prod = ap_int<58>(x) * ap_int<20>(CORDIC_KINV);
    ap_int<58> m = (prod + (ap_int<58>(1) << (CORDIC_KINV_FRAC + CORDIC_GUARD - 1)))
                   >> (CORDIC_KINV_FRAC + CORDIC_GUARD);
    if (m < 0)                       mag = 0;
    else if (m > ap_int<58>(0xFFFFFFFFLL)) mag = 0xFFFFFFFF;
    else                             mag = m;
    ap_int<33> zr = ap_int<33>(z) + (1 << 15);
    phase = zr >> 16;
}

void cordic_stage(hls::stream<avg_tok_t>& in, hls::stream<pol_tok_t>& out,
                  ap_uint<16> num_points) {
COR_POINT:
    for (ap_uint<16> p = 0; p < num_points; p++) {
#pragma HLS LOOP_TRIPCOUNT min=1 max=1 avg=1
        avg_tok_t a = in.read();
        pol_tok_t o;
    COR_CH:
        for (int ch = 0; ch < 2; ch++) {
#pragma HLS UNROLL
            cordic_vec(a.v[2 * ch], a.v[2 * ch + 1], o.mag[ch], o.ph[ch]);
        }
        out.write(o);
    }
}

// ======================================================================
// M8  Result packer: 4 x 32-bit words per point, TLAST on the 4th
//   w0 = {point_idx[15:0], flags[15:0]}   flags: b0 clip ch0, b1 clip ch1, b2 FIR sat
//   w1 = mag_ref    w2 = mag_meas    w3 = {phase_ref[15:0], phase_meas[15:0]}
// ======================================================================
void packer(hls::stream<pol_tok_t>& in, hls::stream<ap_uint<2> >& clip_flags,
            hls::stream<ap_uint<1> >& sat_flags, hls::stream<axis32_t>& out,
            ap_uint<16> num_points) {
PACK_POINT:
    for (ap_uint<16> p = 0; p < num_points; p++) {
#pragma HLS LOOP_TRIPCOUNT min=1 max=1 avg=1
        pol_tok_t r = in.read();
        ap_uint<2> clip = clip_flags.read();
        ap_uint<1> sat = sat_flags.read();
        ap_uint<16> flags = 0;
        flags.range(1, 0) = clip;
        flags[2] = sat;
        ap_uint<32> w[4];
        w[0] = (ap_uint<32>(p) << 16) | flags;
        w[1] = r.mag[0];
        w[2] = r.mag[1];
        w[3] = (ap_uint<32>(ap_uint<16>(r.ph[0])) << 16) | ap_uint<16>(r.ph[1]);
    PACK_WORD:
        for (int k = 0; k < 4; k++) {
#pragma HLS PIPELINE II=1
            axis32_t b;
            b.data = w[k];
            b.keep = -1;
            b.strb = -1;
            b.last = (k == 3);
            out.write(b);
        }
    }
}

// ======================================================================
// Top level
// ======================================================================
void iq_receiver(hls::stream<axis32_t>& s_axis_adc,
                 hls::stream<axis32_t>& m_axis_result,
                 ap_uint<32> phase_inc,
                 ap_uint<5>  avg_log2m,
                 ap_uint<16> settle,
                 ap_uint<16> num_points) {
#pragma HLS INTERFACE mode=axis      port=s_axis_adc
#pragma HLS INTERFACE mode=axis      port=m_axis_result
#pragma HLS INTERFACE mode=s_axilite port=phase_inc  bundle=ctrl
#pragma HLS INTERFACE mode=s_axilite port=avg_log2m  bundle=ctrl
#pragma HLS INTERFACE mode=s_axilite port=settle     bundle=ctrl
#pragma HLS INTERFACE mode=s_axilite port=num_points bundle=ctrl
#pragma HLS INTERFACE mode=s_axilite port=return     bundle=ctrl
#pragma HLS DATAFLOW

    hls::stream<nco_tok_t>  s_lo("s_lo");
    hls::stream<mix_tok_t>  s_mix("s_mix");
    hls::stream<cic_tok_t>  s_cic("s_cic");
    hls::stream<fir_tok_t>  s_fir("s_fir");
    hls::stream<avg_tok_t>  s_avg("s_avg");
    hls::stream<pol_tok_t>  s_pol("s_pol");
    hls::stream<ap_uint<2> > s_clip("s_clip");
    hls::stream<ap_uint<1> > s_sat("s_sat");
#pragma HLS STREAM variable=s_lo   depth=4
#pragma HLS STREAM variable=s_mix  depth=4
#pragma HLS STREAM variable=s_cic  depth=4
#pragma HLS STREAM variable=s_fir  depth=4
#pragma HLS STREAM variable=s_avg  depth=2
#pragma HLS STREAM variable=s_pol  depth=2
#pragma HLS STREAM variable=s_clip depth=16
#pragma HLS STREAM variable=s_sat  depth=16

    nco(s_lo, phase_inc, num_points, settle, avg_log2m);
    mixer(s_axis_adc, s_lo, s_mix, s_clip, num_points, settle, avg_log2m);
    cic_decim(s_mix, s_cic, num_points, settle, avg_log2m);
    fir_comp(s_cic, s_fir, s_sat, num_points, settle, avg_log2m);
    averager(s_fir, s_avg, num_points, settle, avg_log2m);
    cordic_stage(s_avg, s_pol, num_points);
    packer(s_pol, s_clip, s_sat, m_axis_result, num_points);
}
