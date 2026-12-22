/* One second of synthetic audio for decoder tests. No microphones or files. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include "SKP_Silk_SDK_API.h"

#ifndef SKP_assert
void SKP_assert(int condition) {
    if (!condition) _Exit(1);
}
#endif

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    int frames = atoi(argv[1]);
    if (frames != 1 && frames != 2 && frames != 5) return 1;
    enum { rate = 24000, perFrame = rate / 50 };
    SKP_int32 bytes = 0;
    if (SKP_Silk_SDK_Get_Encoder_Size(&bytes) || bytes <= 0 || bytes > 1024 * 1024) return 1;
    void *encoder = calloc(1, (size_t)bytes);
    SKP_SILK_SDK_EncControlStruct config = {0};
    if (!encoder || SKP_Silk_SDK_InitEncoder(encoder, &config)) return 1;
    config.API_sampleRate = rate;
    config.maxInternalSampleRate = rate;
    config.bitRate = 18000;
    config.packetSize = frames * perFrame;
    config.complexity = 1;
    config.packetLossPercentage = 0;
    config.useInBandFEC = 0;
    config.useDTX = 0;
    if (frames != 2) putchar(2);
    fputs("#!SILK_V3", stdout);
    for (int i = 0; i < rate; i += config.packetSize) {
        SKP_int16 samples[5 * perFrame];
        SKP_uint8 packet[1024];
        SKP_int16 size = sizeof(packet);
        for (int j = 0; j < config.packetSize; j++) {
            samples[j] = (SKP_int16)(7200.0 * sin((i + j) * 2.0 * M_PI * 440.0 / rate));
        }
        if (SKP_Silk_SDK_Encode(encoder, &config, samples, config.packetSize, packet, &size)
                || size < 4 || size > (int)sizeof(packet)) return 1;
        putchar(size & 255);
        putchar(size >> 8);
        if (fwrite(packet, 1, size, stdout) != (size_t)size) return 1;
    }
    if (frames == 2) { putchar(255); putchar(255); }
    free(encoder);
    return ferror(stdout) || fflush(stdout) != 0;
}
