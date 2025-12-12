cmake_minimum_required(VERSION 3.15)
project(uv_unwrapper)

# Set C++ standard
set(CMAKE_CXX_STANDARD 14)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# Find Eigen3
find_package(Eigen3 3.3 REQUIRED NO_MODULE)

# Add compiler warnings
if(MSVC)
    add_compile_options(/W4)
else()
    add_compile_options(-Wall -Wextra -Wpedantic)
endif()

# Main executable
add_executable(unwrapper
    main.cpp
)

target_link_libraries(unwrapper Eigen3::Eigen)

# Installation
install(TARGETS unwrapper DESTINATION bin)

# Print information
message(STATUS "Build type: ${CMAKE_BUILD_TYPE}")
message(STATUS "C++ compiler: ${CMAKE_CXX_COMPILER}")
message(STATUS "Eigen3 version: ${Eigen3_VERSION}")
