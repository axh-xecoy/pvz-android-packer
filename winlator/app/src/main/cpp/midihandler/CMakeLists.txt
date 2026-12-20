cmake_minimum_required(VERSION 3.22.1)
project(MIDIHandler)

# FluidSynth 2.6 ships its audio codecs as DT_NEEDED dependencies in
# jniLibs. The JNI bridge calls only FluidSynth, and needs no OpenMP.
add_library(fluidsynth SHARED IMPORTED)
set_target_properties(fluidsynth PROPERTIES IMPORTED_LOCATION
        "${CMAKE_CURRENT_SOURCE_DIR}/../../jniLibs/${ANDROID_ABI}/libfluidsynth.so")

add_library(midihandler SHARED midihandler.c)
target_include_directories(midihandler PRIVATE fluidsynth/include)
target_link_libraries(midihandler PRIVATE fluidsynth log)
