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

add_library(gl2jni_shim SHARED jni/gl2jni_shim.c)
target_include_directories(gl2jni_shim PRIVATE jni)
target_link_libraries(gl2jni_shim PRIVATE ${CMAKE_DL_LIBS})

if(NOT ANDROID)
    add_library(fake_original SHARED jni/fake_original.c jni/host_jni_compat.h
                                      jni/fake_original.h)
    target_include_directories(fake_original PRIVATE jni)
endif()
