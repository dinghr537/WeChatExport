/* WeChatSilk. A bounded Tencent/standard SILK v3 file reader for the Skype SDK.
 * Successful stdout is headerless, little-endian, signed mono PCM at 24 kHz.
 * Validate and decode the entire recording before writing any audio.
 */
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "SKP_Silk_SDK_API.h"

/* The vendored SDK's typedef header declares this callback instead of
 * a macro. Fail closed without using any Python binding or abort dialog. */
#ifndef SKP_assert
void SKP_assert(int condition) {
    if (!condition) {
        fputs("WeChatSilk: invalid codec state\n", stderr);
        _Exit(1);
    }
}
#endif

enum {
    RATE = 24000,
    SAMPLES_PER_FRAME = RATE / 50,  /* SDK produces 20 milliseconds per call. */
    MAX_PACKET_FRAMES = 5,
    MAX_PACKET_BYTES = 1024,
    MAX_SECONDS = 600,
    MAX_FRAMES = 50 * MAX_SECONDS,
    MAX_PCM_BYTES = 2 * RATE * MAX_SECONDS,
    MAX_INPUT_BYTES = 8 * 1024 * 1024
};

typedef struct {
    unsigned char *data;
    size_t size;
    size_t capacity;
} Pcm;

static int error(const char *reason) {
    fprintf(stderr, "WeChatSilk: %s\n", reason);
    return 1;
}

static int read_input(const char *path, unsigned char **data, size_t *size) {
    int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) return error("cannot open input");
    struct stat st;
    if (fstat(fd, &st) != 0 || !S_ISREG(st.st_mode) ||
        st.st_size < 1 || st.st_size > MAX_INPUT_BYTES) {
        close(fd);
        return error("expected a non-empty regular file up to 8 MiB");
    }
    *size = (size_t)st.st_size;
    *data = malloc(*size);
    if (!*data) {
        close(fd);
        return error("input allocation failed");
    }
    size_t used = 0;
    while (used < *size) {
        ssize_t count = read(fd, *data + used, *size - used);
        if (count < 0 && errno == EINTR) continue;
        if (count <= 0) {
            close(fd);
            return error("short or failed input read");
        }
        used += (size_t)count;
    }
    unsigned char extra;
    ssize_t more;
    do { more = read(fd, &extra, 1); } while (more < 0 && errno == EINTR);
    close(fd);
    return more == 0 ? 0 : error("input size changed");
}

static int append_frame(Pcm *pcm, const SKP_int16 *samples) {
    const size_t bytes = 2U * SAMPLES_PER_FRAME;
    if (pcm->size > MAX_PCM_BYTES - bytes) return error("audio exceeds 600 seconds");
    if (pcm->capacity < pcm->size + bytes) {
        size_t capacity = pcm->capacity ? pcm->capacity * 2 : 32768;
        if (capacity > MAX_PCM_BYTES) capacity = MAX_PCM_BYTES;
        unsigned char *buffer = realloc(pcm->data, capacity);
        if (!buffer) return error("PCM allocation failed");
        pcm->data = buffer;
        pcm->capacity = capacity;
    }
    for (size_t i = 0; i < SAMPLES_PER_FRAME; ++i) {
        uint16_t sample = (uint16_t)samples[i];
        pcm->data[pcm->size++] = (unsigned char)sample;
        pcm->data[pcm->size++] = (unsigned char)(sample >> 8);
    }
    return 0;
}

static int decode_file(const unsigned char *input, size_t size, Pcm *pcm) {
    static const char header[] = "#!SILK_V3";
    size_t offset = size && input[0] == 2 ? 1 : 0;
    if (size - offset < sizeof(header) - 1 ||
        memcmp(input + offset, header, sizeof(header) - 1) != 0)
        return error("invalid SILK v3 header");
    offset += sizeof(header) - 1;

    SKP_int32 state_bytes = 0;
    if (SKP_Silk_SDK_Get_Decoder_Size(&state_bytes) != 0 ||
        state_bytes < 1 || state_bytes > 1024 * 1024)
        return error("invalid decoder state size");
    void *state = calloc(1, (size_t)state_bytes);
    if (!state) return error("decoder allocation failed");
    if (SKP_Silk_SDK_InitDecoder(state) != 0) {
        free(state);
        return error("decoder initialization failed");
    }
    SKP_SILK_SDK_DecControlStruct control = {0};
    control.API_sampleRate = RATE;
    const char *failure = NULL;
    size_t frames = 0;
    while (offset < size) {
        if (size - offset < 2) {
            failure = "truncated packet size";
            break;
        }
        size_t length = (size_t)input[offset] | ((size_t)input[offset + 1] << 8);
        offset += 2;
        if (length == 0xffffU) {
            if (offset != size) failure = "trailing bytes after end marker";
            break;
        }
        /* The SDK's range coder starts by reading four bytes. */
        if (length < 4 || length > MAX_PACKET_BYTES || length > size - offset) {
            failure = "invalid or truncated packet";
            break;
        }
        unsigned packet_frames = 0;
        do {
            if (++packet_frames > MAX_PACKET_FRAMES || ++frames > MAX_FRAMES) {
                failure = "packet or audio duration limit exceeded";
                break;
            }
            SKP_int16 samples[2 * SAMPLES_PER_FRAME];
            SKP_int16 count = (SKP_int16)(sizeof(samples) / sizeof(samples[0]));
            SKP_int result = SKP_Silk_SDK_Decode(state, &control, 0,
                    input + offset, (SKP_int)length, samples, &count);
            if (result != 0 || count != SAMPLES_PER_FRAME) {
                failure = "SILK decoder rejected packet";
                break;
            }
            if (append_frame(pcm, samples) != 0) {
                free(state);
                return 1;
            }
        } while (control.moreInternalDecoderFrames);
        if (failure) break;
        offset += length;
    }
    free(state);
    if (failure) return error(failure);
    return frames ? 0 : error("empty SILK stream");
}

int main(int argc, char **argv) {
    if (argc != 2) return error("usage: WeChatSilk INPUT_FILE");
    unsigned char *input = NULL;
    size_t size = 0;
    Pcm pcm = {0};
    int result = read_input(argv[1], &input, &size);
    if (!result) result = decode_file(input, size, &pcm);
    free(input);
    if (!result && (fwrite(pcm.data, 1, pcm.size, stdout) != pcm.size || fflush(stdout) != 0))
        result = error("output write failed");
    free(pcm.data);
    return result;
}
