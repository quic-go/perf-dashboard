cmake_minimum_required(VERSION 3.20)
project(msquic-perf)

set(QUIC_BUILD_PERF ON)
set(QUIC_USE_SYSTEM_LIBCRYPTO ON) # the one bundled with MsQuic is too old for ML-KEM
add_subdirectory(/opt/msquic msquic)

add_executable(msquic-perf main.cpp)
target_link_libraries(msquic-perf perflib msquic msquic_platform base_link)
