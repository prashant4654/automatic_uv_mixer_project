#include "unwrapper.hpp"
#include <fstream>
#include <sstream>
#include <string>
#include <cstring>

class OBJLoader {
public:
    static bool loadOBJ(const std::string& filename, Mesh& mesh) {
        std::ifstream file(filename);
        if (!file.is_open()) {
            std::cerr << "Failed to open file: " << filename << std::endl;
            return false;
        }
        
        mesh.vertices.clear();
        mesh.faces.clear();
        
        std::string line;
        while (std::getline(file, line)) {
            if (line.empty() || line[0] == '#') continue;
            
            std::istringstream iss(line);
            std::string prefix;
            iss >> prefix;
            
            if (prefix == "v") {
                // Vertex
                double x, y, z;
                iss >> x >> y >> z;
                mesh.vertices.push_back(Vector3d(x, y, z));
            }
            else if (prefix == "f") {
                // Face
                std::vector<int> indices;
                std::string vertex;
                
                while (iss >> vertex) {
                    // Handle v, v/vt, v/vt/vn, v//vn formats
                    size_t slash = vertex.find('/');
                    std::string index_str = (slash != std::string::npos) 
                                           ? vertex.substr(0, slash) 
                                           : vertex;
                    
                    int idx = std::stoi(index_str) - 1; // OBJ is 1-indexed
                    indices.push_back(idx);
                }
                
                // Triangulate if necessary (simple fan triangulation)
                if (indices.size() >= 3) {
                    for (size_t i = 1; i + 1 < indices.size(); ++i) {
                        mesh.faces.push_back(Vector3i(indices[0], indices[i], indices[i+1]));
                    }
                }
            }
        }
        
        file.close();
        
        std::cout << "Loaded mesh: " << mesh.vertices.size() << " vertices, "
                  << mesh.faces.size() << " faces" << std::endl;
        
        return true;
    }
    
    static bool saveOBJ(const std::string& filename, const Mesh& mesh) {
        std::ofstream file(filename);
        if (!file.is_open()) {
            std::cerr << "Failed to open file for writing: " << filename << std::endl;
            return false;
        }
        
        // Write vertices
        for (const auto& v : mesh.vertices) {
            file << "v " << v.x() << " " << v.y() << " " << v.z() << "\n";
        }
        
        // Write UV coordinates
        for (const auto& uv : mesh.uv_coords) {
            file << "vt " << uv.x() << " " << uv.y() << "\n";
        }
        
        // Write faces with UV indices
        for (const auto& f : mesh.faces) {
            if (!mesh.uv_coords.empty()) {
                file << "f " << (f[0]+1) << "/" << (f[0]+1) << " "
                     << (f[1]+1) << "/" << (f[1]+1) << " "
                     << (f[2]+1) << "/" << (f[2]+1) << "\n";
            } else {
                file << "f " << (f[0]+1) << " " << (f[1]+1) << " " << (f[2]+1) << "\n";
            }
        }
        
        file.close();
        
        std::cout << "Saved mesh to: " << filename << std::endl;
        
        return true;
    }
};

void printUsage(const char* program_name) {
    std::cout << "Usage: " << program_name << " <input.obj> <output.obj> [options]\n";
    std::cout << "Options:\n";
    std::cout << "  --seam-angle=<degrees>  Seam detection angle threshold (default: 60)\n";
    std::cout << "  --margin=<value>        Island margin (default: 0.02)\n";
    std::cout << "  --help                  Show this help message\n";
}

int main(int argc, char* argv[]) {
    if (argc < 3) {
        printUsage(argv[0]);
        return 1;
    }
    
    // Check for help flag
    for (int i = 1; i < argc; ++i) {
        if (strcmp(argv[i], "--help") == 0) {
            printUsage(argv[0]);
            return 0;
        }
    }
    
    std::string input_file = argv[1];
    std::string output_file = argv[2];
    
    // Parse options
    double seam_angle = 60.0;
    double margin = 0.02;
    
    for (int i = 3; i < argc; ++i) {
        std::string arg = argv[i];
        
        if (arg.find("--seam-angle=") == 0) {
            seam_angle = std::stod(arg.substr(13));
        }
        else if (arg.find("--margin=") == 0) {
            margin = std::stod(arg.substr(9));
        }
    }
    
    std::cout << "==================================" << std::endl;
    std::cout << "UV Unwrapper" << std::endl;
    std::cout << "==================================" << std::endl;
    std::cout << "Input: " << input_file << std::endl;
    std::cout << "Output: " << output_file << std::endl;
    std::cout << "Seam angle: " << seam_angle << " degrees" << std::endl;
    std::cout << "Margin: " << margin << std::endl;
    std::cout << "==================================" << std::endl;
    
    // Load mesh
    Mesh mesh;
    if (!OBJLoader::loadOBJ(input_file, mesh)) {
        return 1;
    }
    
    // Unwrap
    UVUnwrapper unwrapper(seam_angle, margin);
    if (!unwrapper.unwrap(mesh)) {
        std::cerr << "Unwrapping failed" << std::endl;
        return 1;
    }
    
    // Save result
    if (!OBJLoader::saveOBJ(output_file, mesh)) {
        return 1;
    }
    
    // Print metrics
    std::cout << "\n==================================" << std::endl;
    std::cout << "Quality Metrics:" << std::endl;
    std::cout << "  Stretch: " << unwrapper.getStretch() << std::endl;
    std::cout << "  Coverage: " << unwrapper.getCoverage() << std::endl;
    std::cout << "==================================" << std::endl;
    
    return 0;
}
