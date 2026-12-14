# T32 "fronteira zero" -- ver docs/re-baseline/T32_NATIVE_BUILD_SCAFFOLD.md.
#
# Alvo Android (cross-compile real, via toolchain do NDK):
#   cmake -S native -B build/native-android-<abi> \
#     -DCMAKE_TOOLCHAIN_FILE=$NDK/build/cmake/android.toolchain.cmake \
#     -DANDROID_ABI=<armeabi-v7a|x86> -DANDROID_PLATFORM=android-19
#   -- só compila gl2jni_shim (nenhuma lógica de jogo reimplementada).
#   Ver native/build_ndk.sh pro comando completo e reprodutível.
#
# Alvo host (sem toolchain Android, pro teste diferencial de
# encaminhamento em docs/re-tools/test_t32_native_build_scaffold.py):
#   cmake -S native -B build/native-host && cmake --build build/native-host
#   -- compila gl2jni_shim E fake_original (biblioteca falsa de teste).

cmake_minimum_required(VERSION 3.22)
project(fft_gl2jni_native C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

add_library(gl2jni_shim SHARED jni/gl2jni_shim.c jni/splice_runtime.c
                                jni/splice_t33_getslformat.c
                                jni/splice_t33_stop.c
                                splice/t33_getslformat_replacement.c)
target_include_directories(gl2jni_shim PRIVATE jni)
target_link_libraries(gl2jni_shim PRIVATE ${CMAKE_DL_LIBS})

if(ANDROID AND ANDROID_ABI STREQUAL "armeabi-v7a")
    # T33 (4o passo): o call site real que sera patchado (0xbbf04, na
    # .so original) e ARM classico, nao Thumb -- confirmado pela
    # aritmetica do `bl` (0xEB000000 | imm24) ja validada em T33
    # passo 1 contra os bytes reais. O NDK compila armeabi-v7a em
    # Thumb-2 por padrao; um `bl` ARM->Thumb sem troca de modo (sem
    # `blx`) corromperia a execucao. Forcar estes dois fontes pra ARM
    # puro evita ter que reimplementar o patch como `blx` (mudaria a
    # aritmetica ja testada). Ver secao 3 do PRD.
    set_source_files_properties(
        jni/splice_t33_getslformat.c
        splice/t33_getslformat_replacement.c
        jni/splice_t33_stop.c
        PROPERTIES COMPILE_OPTIONS "-marm")
endif()

if(NOT ANDROID)
    add_library(fake_original SHARED jni/fake_original.c jni/host_jni_compat.h
                                      jni/fake_original.h)
    target_include_directories(fake_original PRIVATE jni)

    # T33 (4o passo): mecanismo de splicing isolado numa biblioteca
    # host-only, sem o resto do shim JNI -- testavel diretamente via
    # ctypes em docs/re-tools/test_t34_shim_splice_integration.py,
    # sem precisar de toolchain ARM. Ver
    # docs/re-baseline/T33_SHIM_SPLICE_INTEGRATION_PRD.md secao 7.
    add_library(splice_runtime_host SHARED jni/splice_runtime.c)
    target_include_directories(splice_runtime_host PRIVATE jni)
endif()

# Bounded decoder for host differential tests and native integration.
# Deliberately does not intercept the legacy ABI, which carries no capacity.
option(FFT_BUILD_BOUNDED_DECODER "Build the bounded record decoder" OFF)
if(FFT_BUILD_BOUNDED_DECODER)
    find_package(ZLIB REQUIRED)
    add_library(fft_decode_record STATIC decoder/decode_record.c)
    target_include_directories(fft_decode_record PUBLIC decoder)
    target_link_libraries(fft_decode_record PUBLIC ZLIB::ZLIB)
endif()
