#!/bin/bash
# Build script for UV Unwrapper

set -e  # Exit on error

echo "=================================="
echo "UV Unwrapper - Build Script"
echo "=================================="

# Check if Eigen is installed
echo "Checking for Eigen..."
if ! command -v cmake &> /dev/null; then
    echo "Error: CMake not found. Please install CMake 3.15+"
    exit 1
fi

# Create build directory
echo "Creating build directory..."
if [ -d "build" ]; then
    echo "Build directory exists. Cleaning..."
    rm -rf build
fi
mkdir build
cd build

# Configure
echo "Configuring with CMake..."
cmake .. -DCMAKE_BUILD_TYPE=Release

# Build
echo "Building..."
cmake --build . --config Release

echo ""
echo "=================================="
echo "Build complete!"
echo "=================================="
echo "Executable location: build/unwrapper"
echo ""
echo "Test with:"
echo "  ./unwrapper input.obj output.obj"
echo ""

# Test if build was successful
if [ -f "unwrapper" ]; then
    echo "✓ Build successful"
    
    # Make executable
    chmod +x unwrapper
    
    # Show version/help
    echo ""
    echo "Running unwrapper --help:"
    ./unwrapper --help || echo "(Help not implemented yet)"
else
    echo "✗ Build failed - executable not found"
    exit 1
fi
