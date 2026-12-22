// Fixed-entry, relocatable backend. Never select a script or Python installation
// from arguments, the environment, a backup, or the current working directory.
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int unavailable(void) {
    fputs("{\"error\":\"应用内的读取组件不完整，请重新下载完整的应用。\"}\n", stdout);
    return 1;
}

static int path_in(char *dst, const char *dir, const char *relative) {
    struct stat st;
    int n = snprintf(dst, PATH_MAX, "%s/%s", dir, relative);
    return n > 0 && n < PATH_MAX && lstat(dst, &st) == 0 &&
        S_ISREG(st.st_mode) && st.st_size > 0;
}

int main(int argc, char **argv) {
    uint32_t size = PATH_MAX;
    char raw[PATH_MAX], binary[PATH_MAX], root[PATH_MAX];
    char script[PATH_MAX], archive[PATH_MAX];
    if (_NSGetExecutablePath(raw, &size) != 0 || !realpath(raw, binary)) return unavailable();
    strlcpy(root, binary, sizeof(root));
    char *slash = strrchr(root, '/');
    if (!slash) return unavailable();
    *slash = '\0';
    slash = strrchr(root, '/');
    if (!slash || strcmp(slash, "/MacOS")) return unavailable();
    *slash = '\0';
    if (!path_in(script, root, "Resources/wechat_txt.py") ||
        !path_in(archive, root, "Resources/stdlib.zip")) return unavailable();

    // zoneinfo must not consult a build machine's sysconfig or an external
    // package. Use the system time zone database installed with macOS.
    unsetenv("_PYTHON_SYSCONFIGDATA_NAME");
    unsetenv("_PYTHON_SYSCONFIGDATA_PATH");
    if (setenv("PYTHONTZPATH", "/usr/share/zoneinfo", 1)) return unavailable();
    PyPreConfig pre;
    PyPreConfig_InitIsolatedConfig(&pre);
    pre.utf8_mode = 1;
    if (PyStatus_Exception(Py_PreInitialize(&pre))) return unavailable();
    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    config.parse_argv = 0;
    config.site_import = 0;
    config.write_bytecode = 0;
    config.module_search_paths_set = 1;
    config.install_signal_handlers = 1;
    config.use_environment = 0;
    config.user_site_directory = 0;
    config.safe_path = 1;
    config.pathconfig_warnings = 0;
    wchar_t *library = Py_DecodeLocale(archive, NULL);
    if (!library) goto error;
    PyStatus result = PyWideStringList_Append(&config.module_search_paths, library);
    PyMem_RawFree(library);
    if (PyStatus_Exception(result)) goto error;

#define SET_BYTES(field, value) do { \
    if (PyStatus_Exception(PyConfig_SetBytesString(&config, &config.field, value))) goto error; \
} while (0)
    SET_BYTES(program_name, binary);
    SET_BYTES(executable, binary);
    SET_BYTES(home, root);
    SET_BYTES(run_filename, script);
    SET_BYTES(stdio_encoding, "utf-8");
    argv[0] = script;
    if (PyStatus_Exception(PyConfig_SetBytesArgv(&config, argc, argv))) goto error;
    if (PyStatus_Exception(Py_InitializeFromConfig(&config))) goto error;
    PyConfig_Clear(&config);
    return Py_RunMain();

error:
    PyConfig_Clear(&config);
    return unavailable();
}
