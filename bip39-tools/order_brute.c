// order_brute.c — full permutation space over the 24 polynomial words:
//   8! row orders x 6^8 within-row permutations = 67,696,281,600 orderings.
// BIP39 checksum prefilter in C (OpenMP); survivors written as binary records
// of 24 x uint16 (1-based indices, little endian) to ./surv/surv_<thread>.bin
//
// build: gcc -O3 -march=native -fopenmp -o order_brute order_brute.c
// run:   mkdir -p surv && OMP_NUM_THREADS=64 ./order_brute
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <stdlib.h>
#include <omp.h>

static const int ROWS[8][3] = {
    {113, 923, 1599}, {343, 1080, 1614}, {673, 1169, 1748}, {627, 1225, 1757},
    {670, 1227, 1894}, {901, 1362, 1944}, {682, 1578, 2013}, {500, 1387, 2016},
};

/* ---- SHA-256 minimal ---- */
static const uint32_t K256[64] = {
0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2};
#define ROR32(x,n) (((x) >> (n)) | ((x) << (32-(n))))

/* SHA-256 of exactly 32 bytes of data (single padding block, feed-forward incl.) */
static void sha256_msg32(const uint8_t *msg32, uint8_t *out32) {
    uint32_t w[64];
    for (int i = 0; i < 8; i++)
        w[i] = ((uint32_t)msg32[4*i]<<24)|((uint32_t)msg32[4*i+1]<<16)|((uint32_t)msg32[4*i+2]<<8)|msg32[4*i+3];
    w[8] = 0x80000000u;
    for (int i = 9; i < 15; i++) w[i] = 0;
    w[15] = 256; /* bit length */
    for (int i = 16; i < 64; i++) {
        uint32_t s0 = ROR32(w[i-15],7)^ROR32(w[i-15],18)^(w[i-15]>>3);
        uint32_t s1 = ROR32(w[i-2],17)^ROR32(w[i-2],19)^(w[i-2]>>10);
        w[i] = w[i-16]+s0+w[i-7]+s1;
    }
    uint32_t v[8] = {0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,
                     0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
    for (int t = 0; t < 64; t++) {
        uint32_t S1 = ROR32(v[4],6)^ROR32(v[4],11)^ROR32(v[4],25);
        uint32_t ch = (v[4] & v[5]) ^ ((~v[4]) & v[6]);
        uint32_t t1 = v[7] + S1 + ch + K256[t] + w[t];
        uint32_t S0 = ROR32(v[0],2)^ROR32(v[0],13)^ROR32(v[0],22);
        uint32_t mj = (v[0] & v[1]) ^ (v[0] & v[2]) ^ (v[1] & v[2]);
        uint32_t t2 = S0 + mj;
        v[7]=v[6]; v[6]=v[5]; v[5]=v[4]; v[4]=v[3]+t1; v[3]=v[2]; v[2]=v[1]; v[1]=v[0]; v[0]=t1+t2;
    }
    static const uint32_t IV[8] = {0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,
                                   0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
    for (int i = 0; i < 8; i++) {
        uint32_t r = v[i] + IV[i]; /* feed-forward: working state += IV */
        out32[4*i]   = (uint8_t)(r>>24); out32[4*i+1] = (uint8_t)(r>>16);
        out32[4*i+2] = (uint8_t)(r>>8);  out32[4*i+3] = (uint8_t)r;
    }
}

static const int PERMS[6][3] = {{0,1,2},{0,2,1},{1,0,2},{1,2,0},{2,0,1},{2,1,0}};

int main(int argc, char **argv) {
    long g_lo = 0, g_hi = 40320;
    if (argc >= 3) { g_lo = atol(argv[1]); g_hi = atol(argv[2]); }
    /* precompute 8! row orders via next_permutation */
    int *gorders = malloc(sizeof(int) * 40320 * 8);
    int p[8] = {0,1,2,3,4,5,6,7};
    for (int g = 0; g < 40320; g++) {
        memcpy(gorders + g*8, p, sizeof p);
        int i = 7;
        while (i > 0 && p[i-1] >= p[i]) i--;
        if (i > 0) {
            int j = 7;
            while (p[j] <= p[i-1]) j--;
            int t = p[i-1]; p[i-1] = p[j]; p[j] = t;
        }
        for (int a = i, b = 7; a < b; a++, b--) { int t = p[a]; p[a] = p[b]; p[b] = t; }
    }

    #pragma omp parallel
    {
        int tid = omp_get_thread_num();
        char fn[128];
        snprintf(fn, sizeof fn, "surv/surv_%03d.bin", tid);
        FILE *out = fopen(fn, "wb");
        enum { BUFSZ = 4096 };
        uint16_t *buf = malloc(sizeof(uint16_t) * 24 * BUFSZ);
        int nbuf = 0;
        uint64_t surv = 0, total = 0;
        #pragma omp for schedule(static)
        for (long g = g_lo; g < g_hi; g++) {
            const int *go = gorders + g*8;
            for (long m = 0; m < 1679616L; m++) {
                long mm = m;
                uint8_t ent[33];
                ent[32] = 0;
                memset(ent, 0, 32);
                uint16_t rec[24];
                int bit = 0;
                int k = 0;
                for (int r = 0; r < 8; r++) {
                    long d = mm % 6; mm /= 6;
                    const int *pr = PERMS[d];
                    const int *row = ROWS[go[r]];
                    for (int q = 0; q < 3; q++) {
                        int idx = row[pr[q]];
                        rec[k++] = (uint16_t)idx;
                        uint32_t v = (uint32_t)(idx - 1);
                        for (int b = 10; b >= 0; b--) {
                            if ((v >> b) & 1) ent[bit >> 3] |= (uint8_t)(0x80 >> (bit & 7));
                            bit++;
                        }
                    }
                }
                uint8_t dg[32];
                sha256_msg32(ent, dg);
                total++;
                if (ent[32] == dg[0]) {
                    surv++;
                    memcpy(buf + nbuf*24, rec, sizeof(rec));
                    nbuf++;
                    if (nbuf == BUFSZ) { fwrite(buf, sizeof(uint16_t), 24*BUFSZ, out); nbuf = 0; }
                }
            }
            #pragma omp critical(progress)
            {
                static uint64_t done = 0;
                done++;
                if (done % 2000 == 0)
                    fprintf(stderr, "gorders done=%llu/40320\n", (unsigned long long)done);
            }
        }
        if (nbuf) fwrite(buf, sizeof(uint16_t), 24*nbuf, out);
        fclose(out);
        fprintf(stderr, "thread %d: total=%llu surv=%llu -> %s\n", tid,
                (unsigned long long)total, (unsigned long long)surv, fn);
        free(buf);
    }
    return 0;
}
