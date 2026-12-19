cmake_minimum_required(VERSION 3.22.1)

# Android 15+ 设备要求 16 KB 页对齐；NDK 24 默认按 4 KB 链接，
# 不打这个参数会在启动时弹「不符含 16 KB 对齐要求」的系统警告。
add_link_options(-Wl,-z,max-page-size=16384)

add_subdirectory(winlator)
add_subdirectory(vortekrenderer)
add_subdirectory(virglrenderer)
add_subdirectory(midihandler)
add_subdirectory(libadrenotools)
add_subdirectory(gladiorenderer)