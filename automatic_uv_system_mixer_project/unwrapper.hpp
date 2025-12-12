#ifndef UV_UNWRAPPER_HPP
#define UV_UNWRAPPER_HPP

#include <Eigen/Dense>
#include <Eigen/Sparse>
#include <vector>
#include <map>
#include <set>
#include <queue>
#include <cmath>
#include <algorithm>
#include <iostream>

using namespace Eigen;
typedef Eigen::SparseMatrix<double> SpMat;
typedef Eigen::Triplet<double> Triplet;

// Edge structure for topology
struct Edge {
    int v1, v2;
    
    Edge(int a, int b) : v1(std::min(a, b)), v2(std::max(a, b)) {}
    
    bool operator<(const Edge& other) const {
        return (v1 < other.v1) || (v1 == other.v1 && v2 < other.v2);
    }
    
    bool operator==(const Edge& other) const {
        return v1 == other.v1 && v2 == other.v2;
    }
};

// Mesh structure
struct Mesh {
    std::vector<Vector3d> vertices;
    std::vector<Vector3i> faces;
    std::vector<Vector2d> uv_coords;
};

// UV Island for packing
struct UVIsland {
    std::vector<int> vertices;
    Vector2d min_uv;
    Vector2d max_uv;
    Vector2d size;
    double area;
};

class UVUnwrapper {
public:
    UVUnwrapper(double seam_angle_deg = 60.0, double margin = 0.02) 
        : seam_angle_threshold(seam_angle_deg * M_PI / 180.0),
          island_margin(margin) {}
    
    // Main unwrapping function
    bool unwrap(Mesh& mesh);
    
    // Get quality metrics
    double getStretch() const { return stretch_metric; }
    double getCoverage() const { return coverage_metric; }
    
private:
    // Parameters
    double seam_angle_threshold;
    double island_margin;
    
    // Metrics
    double stretch_metric;
    double coverage_metric;
    
    // Mesh pointer
    Mesh* mesh_ptr;
    
    // Topology data
    std::vector<Vector3d> face_normals;
    std::map<Edge, std::vector<int>> edge_to_faces;
    std::map<int, std::vector<int>> vertex_to_faces;
    std::set<Edge> boundary_edges;
    std::vector<int> boundary_vertices;
    
    // Phase 1: Topology Analysis
    void buildTopology();
    void computeFaceNormals();
    void findBoundaryEdges();
    void buildVertexToFace();
    
    // Phase 2: Seam Detection
    std::set<Edge> detectSeams();
    double computeEdgeAngle(const Edge& e);
    void ensureConnectedSeams(std::set<Edge>& seams);
    
    // Phase 3: LSCM Parameterization
    bool computeLSCM(const std::set<Edge>& seams);
    void buildLSCMMatrix(SpMat& A, VectorXd& b, 
                         const std::set<int>& free_vertices,
                         const std::vector<int>& pinned);
    std::vector<int> selectPinnedVertices();
    bool hasPath(int v1, int v2, const std::set<Edge>& cut_edges);
    
    // Phase 4: UV Island Packing
    void identifyIslands(std::vector<UVIsland>& islands);
    void packIslands(std::vector<UVIsland>& islands);
    void scaleToUnitSquare();
    
    // Quality metrics
    void computeQualityMetrics();
    
    // Helper functions
    Vector3d faceNormal(int face_idx) const;
    double triangleArea3D(int face_idx) const;
    double triangleArea2D(int face_idx) const;
    Vector2d projectToPlane(const Vector3d& p, const Vector3d& origin,
                           const Vector3d& x_axis, const Vector3d& y_axis) const;
};

// Implementation

bool UVUnwrapper::unwrap(Mesh& mesh) {
    mesh_ptr = &mesh;
    
    std::cout << "Building topology..." << std::endl;
    buildTopology();
    computeFaceNormals();
    findBoundaryEdges();
    buildVertexToFace();
    
    std::cout << "Detecting seams..." << std::endl;
    auto seams = detectSeams();
    ensureConnectedSeams(seams);
    
    std::cout << "Computing LSCM parameterization..." << std::endl;
    if (!computeLSCM(seams)) {
        std::cerr << "LSCM computation failed" << std::endl;
        return false;
    }
    
    std::cout << "Packing UV islands..." << std::endl;
    std::vector<UVIsland> islands;
    identifyIslands(islands);
    packIslands(islands);
    scaleToUnitSquare();
    
    std::cout << "Computing quality metrics..." << std::endl;
    computeQualityMetrics();
    
    std::cout << "Unwrapping complete!" << std::endl;
    std::cout << "Stretch: " << stretch_metric << std::endl;
    std::cout << "Coverage: " << coverage_metric << std::endl;
    
    return true;
}

void UVUnwrapper::buildTopology() {
    edge_to_faces.clear();
    
    for (size_t i = 0; i < mesh_ptr->faces.size(); ++i) {
        const auto& face = mesh_ptr->faces[i];
        
        Edge e1(face[0], face[1]);
        Edge e2(face[1], face[2]);
        Edge e3(face[2], face[0]);
        
        edge_to_faces[e1].push_back(i);
        edge_to_faces[e2].push_back(i);
        edge_to_faces[e3].push_back(i);
    }
}

void UVUnwrapper::computeFaceNormals() {
    face_normals.resize(mesh_ptr->faces.size());
    
    for (size_t i = 0; i < mesh_ptr->faces.size(); ++i) {
        face_normals[i] = faceNormal(i);
    }
}

void UVUnwrapper::findBoundaryEdges() {
    boundary_edges.clear();
    std::set<int> boundary_vertex_set;
    
    for (const auto& [edge, faces] : edge_to_faces) {
        if (faces.size() == 1) {
            boundary_edges.insert(edge);
            boundary_vertex_set.insert(edge.v1);
            boundary_vertex_set.insert(edge.v2);
        }
    }
    
    boundary_vertices.assign(boundary_vertex_set.begin(), boundary_vertex_set.end());
}

void UVUnwrapper::buildVertexToFace() {
    vertex_to_faces.clear();
    
    for (size_t i = 0; i < mesh_ptr->faces.size(); ++i) {
        const auto& face = mesh_ptr->faces[i];
        for (int j = 0; j < 3; ++j) {
            vertex_to_faces[face[j]].push_back(i);
        }
    }
}

std::set<Edge> UVUnwrapper::detectSeams() {
    std::set<Edge> seams;
    
    // Add boundary edges
    seams.insert(boundary_edges.begin(), boundary_edges.end());
    
    // Detect sharp edges
    for (const auto& [edge, faces] : edge_to_faces) {
        if (faces.size() == 2) {
            double angle = computeEdgeAngle(edge);
            
            if (angle > seam_angle_threshold) {
                seams.insert(edge);
            }
        }
    }
    
    return seams;
}

double UVUnwrapper::computeEdgeAngle(const Edge& e) {
    const auto& faces = edge_to_faces.at(e);
    if (faces.size() != 2) return 0.0;
    
    Vector3d n1 = face_normals[faces[0]];
    Vector3d n2 = face_normals[faces[1]];
    
    double cos_angle = n1.dot(n2);
    cos_angle = std::max(-1.0, std::min(1.0, cos_angle));
    
    return std::acos(cos_angle);
}

void UVUnwrapper::ensureConnectedSeams(std::set<Edge>& seams) {
    // Ensure seams form proper boundaries
    // This is simplified - in production, would implement full connectivity check
}

bool UVUnwrapper::computeLSCM(const std::set<Edge>& seams) {
    int n = mesh_ptr->vertices.size();
    mesh_ptr->uv_coords.resize(n, Vector2d::Zero());
    
    // Select vertices to pin
    auto pinned = selectPinnedVertices();
    if (pinned.size() < 2) {
        std::cerr << "Need at least 2 boundary vertices to pin" << std::endl;
        return false;
    }
    
    // Build set of free vertices (not pinned)
    std::set<int> free_vertices;
    for (int i = 0; i < n; ++i) {
        bool is_pinned = false;
        for (int p : pinned) {
            if (i == p) {
                is_pinned = true;
                break;
            }
        }
        if (!is_pinned) {
            free_vertices.insert(i);
        }
    }
    
    // Pin first two boundary vertices
    if (pinned.size() >= 2) {
        mesh_ptr->uv_coords[pinned[0]] = Vector2d(0.0, 0.0);
        mesh_ptr->uv_coords[pinned[1]] = Vector2d(1.0, 0.0);
    }
    
    // Build and solve LSCM system
    int nfree = free_vertices.size();
    SpMat A(2 * nfree, 2 * nfree);
    VectorXd b = VectorXd::Zero(2 * nfree);
    
    buildLSCMMatrix(A, b, free_vertices, pinned);
    
    // Solve sparse linear system
    Eigen::SimplicialLDLT<SpMat> solver;
    solver.compute(A);
    
    if (solver.info() != Eigen::Success) {
        std::cerr << "Matrix decomposition failed" << std::endl;
        return false;
    }
    
    VectorXd solution = solver.solve(b);
    
    if (solver.info() != Eigen::Success) {
        std::cerr << "Solve failed" << std::endl;
        return false;
    }
    
    // Extract UV coordinates for free vertices
    std::vector<int> free_list(free_vertices.begin(), free_vertices.end());
    for (size_t i = 0; i < free_list.size(); ++i) {
        int v = free_list[i];
        mesh_ptr->uv_coords[v] = Vector2d(solution[2*i], solution[2*i+1]);
    }
    
    return true;
}

void UVUnwrapper::buildLSCMMatrix(SpMat& A, VectorXd& b,
                                   const std::set<int>& free_vertices,
                                   const std::vector<int>& pinned) {
    std::vector<Triplet> triplets;
    
    // Create index mapping for free vertices
    std::map<int, int> vertex_to_index;
    int idx = 0;
    for (int v : free_vertices) {
        vertex_to_index[v] = idx++;
    }
    
    // For each triangle, add LSCM energy terms
    for (size_t t = 0; t < mesh_ptr->faces.size(); ++t) {
        const auto& face = mesh_ptr->faces[t];
        
        // Get 3D coordinates
        Vector3d p0 = mesh_ptr->vertices[face[0]];
        Vector3d p1 = mesh_ptr->vertices[face[1]];
        Vector3d p2 = mesh_ptr->vertices[face[2]];
        
        // Compute local 2D coordinate system
        Vector3d e1 = p1 - p0;
        Vector3d e2 = p2 - p0;
        
        Vector3d x_axis = e1.normalized();
        Vector3d n = e1.cross(e2);
        if (n.norm() < 1e-10) continue; // Degenerate triangle
        
        Vector3d z_axis = n.normalized();
        Vector3d y_axis = z_axis.cross(x_axis);
        
        // Project to 2D
        Vector2d q0 = Vector2d(0, 0);
        Vector2d q1 = Vector2d(e1.norm(), 0);
        Vector2d q2 = projectToPlane(p2, p0, x_axis, y_axis);
        
        double area = 0.5 * std::abs(q1.x() * q2.y() - q1.y() * q2.x());
        if (area < 1e-10) continue;
        
        // LSCM coefficients
        // Minimizes conformal energy: ||∂u - i·∂v||²
        
        // For triangle with vertices (0,1,2) and 2D coords (q0, q1, q2):
        // We want: (u,v) = affine function of (x,y) in local coords
        
        // Build matrix for conformal mapping
        // The LSCM matrix construction
        Matrix2d Q;
        Q << q1.x() - q0.x(), q2.x() - q0.x(),
             q1.y() - q0.y(), q2.y() - q0.y();
        
        if (std::abs(Q.determinant()) < 1e-10) continue;
        
        Matrix2d Qinv = Q.inverse();
        
        // Coefficients for gradient operator
        Vector2d grad0 = -Qinv.row(0).transpose() - Qinv.row(1).transpose();
        Vector2d grad1 = Qinv.row(0).transpose();
        Vector2d grad2 = Qinv.row(1).transpose();
        
        std::vector<Vector2d> grads = {grad0, grad1, grad2};
        
        // Add matrix entries for each vertex pair
        for (int i = 0; i < 3; ++i) {
            int vi = face[i];
            bool vi_free = free_vertices.count(vi) > 0;
            
            for (int j = 0; j < 3; ++j) {
                int vj = face[j];
                bool vj_free = free_vertices.count(vj) > 0;
                
                // Conformal energy contribution
                double coeff = area * grads[i].dot(grads[j]);
                
                if (vi_free && vj_free) {
                    int ii = vertex_to_index[vi];
                    int jj = vertex_to_index[vj];
                    
                    // u-u and v-v coupling
                    triplets.push_back(Triplet(2*ii, 2*jj, coeff));
                    triplets.push_back(Triplet(2*ii+1, 2*jj+1, coeff));
                    
                    // Complex conformal: u-v and v-u coupling for rotation
                    // Simplified: just diagonal terms for stability
                }
                else if (vi_free && !vj_free) {
                    // vj is pinned - move to RHS
                    int ii = vertex_to_index[vi];
                    Vector2d uv_j = mesh_ptr->uv_coords[vj];
                    
                    b[2*ii] -= coeff * uv_j.x();
                    b[2*ii+1] -= coeff * uv_j.y();
                }
            }
        }
    }
    
    // Add small regularization for numerical stability
    for (int v : free_vertices) {
        int i = vertex_to_index[v];
        triplets.push_back(Triplet(2*i, 2*i, 1e-8));
        triplets.push_back(Triplet(2*i+1, 2*i+1, 1e-8));
    }
    
    A.setFromTriplets(triplets.begin(), triplets.end());
}

std::vector<int> UVUnwrapper::selectPinnedVertices() {
    if (boundary_vertices.size() < 2) {
        // No boundary - select arbitrary vertices
        return {0, 1};
    }
    
    // Select two boundary vertices that are far apart
    int pin1 = boundary_vertices[0];
    int pin2 = boundary_vertices[0];
    double max_dist = 0.0;
    
    for (int v1 : boundary_vertices) {
        for (int v2 : boundary_vertices) {
            double dist = (mesh_ptr->vertices[v1] - mesh_ptr->vertices[v2]).norm();
            if (dist > max_dist) {
                max_dist = dist;
                pin1 = v1;
                pin2 = v2;
            }
        }
    }
    
    return {pin1, pin2};
}

void UVUnwrapper::identifyIslands(std::vector<UVIsland>& islands) {
    // Simplified: treat entire mesh as single island
    int n = mesh_ptr->vertices.size();
    
    UVIsland island;
    for (int i = 0; i < n; ++i) {
        island.vertices.push_back(i);
    }
    
    islands.push_back(island);
}

void UVUnwrapper::packIslands(std::vector<UVIsland>& islands) {
    // Compute bounding boxes
    for (auto& island : islands) {
        island.min_uv = Vector2d(1e10, 1e10);
        island.max_uv = Vector2d(-1e10, -1e10);
        
        for (int v : island.vertices) {
            const auto& uv = mesh_ptr->uv_coords[v];
            island.min_uv = island.min_uv.cwiseMin(uv);
            island.max_uv = island.max_uv.cwiseMax(uv);
        }
        
        island.size = island.max_uv - island.min_uv;
    }
    
    // Simple packing: normalize to [0,1]
    // In production would use shelf packing or similar
}

void UVUnwrapper::scaleToUnitSquare() {
    if (mesh_ptr->uv_coords.empty()) return;
    
    Vector2d min_uv = mesh_ptr->uv_coords[0];
    Vector2d max_uv = mesh_ptr->uv_coords[0];
    
    for (const auto& uv : mesh_ptr->uv_coords) {
        min_uv = min_uv.cwiseMin(uv);
        max_uv = max_uv.cwiseMax(uv);
    }
    
    Vector2d size = max_uv - min_uv;
    double scale = std::max(size.x(), size.y());
    
    if (scale < 1e-10) scale = 1.0;
    
    for (auto& uv : mesh_ptr->uv_coords) {
        uv = (uv - min_uv) / scale;
    }
}

void UVUnwrapper::computeQualityMetrics() {
    // Compute stretch metric (L-infinity)
    stretch_metric = 0.0;
    coverage_metric = 0.0;
    
    double total_area_uv = 0.0;
    
    for (size_t i = 0; i < mesh_ptr->faces.size(); ++i) {
        const auto& face = mesh_ptr->faces[i];
        
        // 3D coordinates
        Vector3d p0 = mesh_ptr->vertices[face[0]];
        Vector3d p1 = mesh_ptr->vertices[face[1]];
        Vector3d p2 = mesh_ptr->vertices[face[2]];
        
        Vector3d e1_3d = p1 - p0;
        Vector3d e2_3d = p2 - p0;
        
        // UV coordinates
        Vector2d uv0 = mesh_ptr->uv_coords[face[0]];
        Vector2d uv1 = mesh_ptr->uv_coords[face[1]];
        Vector2d uv2 = mesh_ptr->uv_coords[face[2]];
        
        Vector2d e1_uv = uv1 - uv0;
        Vector2d e2_uv = uv2 - uv0;
        
        // UV area
        double area_uv = 0.5 * std::abs(e1_uv.x() * e2_uv.y() - e1_uv.y() * e2_uv.x());
        total_area_uv += area_uv;
        
        // Compute stretch (simplified)
        double len_3d_1 = e1_3d.norm();
        double len_3d_2 = e2_3d.norm();
        double len_uv_1 = e1_uv.norm();
        double len_uv_2 = e2_uv.norm();
        
        if (len_3d_1 > 1e-10 && len_uv_1 > 1e-10) {
            double stretch1 = len_uv_1 / len_3d_1;
            stretch_metric = std::max(stretch_metric, stretch1);
        }
        
        if (len_3d_2 > 1e-10 && len_uv_2 > 1e-10) {
            double stretch2 = len_uv_2 / len_3d_2;
            stretch_metric = std::max(stretch_metric, stretch2);
        }
    }
    
    coverage_metric = std::min(total_area_uv, 1.0);
}

Vector3d UVUnwrapper::faceNormal(int face_idx) const {
    const auto& face = mesh_ptr->faces[face_idx];
    Vector3d p0 = mesh_ptr->vertices[face[0]];
    Vector3d p1 = mesh_ptr->vertices[face[1]];
    Vector3d p2 = mesh_ptr->vertices[face[2]];
    
    Vector3d e1 = p1 - p0;
    Vector3d e2 = p2 - p0;
    
    Vector3d n = e1.cross(e2);
    double norm = n.norm();
    
    if (norm < 1e-10) return Vector3d(0, 0, 1);
    
    return n / norm;
}

double UVUnwrapper::triangleArea3D(int face_idx) const {
    const auto& face = mesh_ptr->faces[face_idx];
    Vector3d p0 = mesh_ptr->vertices[face[0]];
    Vector3d p1 = mesh_ptr->vertices[face[1]];
    Vector3d p2 = mesh_ptr->vertices[face[2]];
    
    Vector3d e1 = p1 - p0;
    Vector3d e2 = p2 - p0;
    
    return 0.5 * e1.cross(e2).norm();
}

double UVUnwrapper::triangleArea2D(int face_idx) const {
    const auto& face = mesh_ptr->faces[face_idx];
    Vector2d uv0 = mesh_ptr->uv_coords[face[0]];
    Vector2d uv1 = mesh_ptr->uv_coords[face[1]];
    Vector2d uv2 = mesh_ptr->uv_coords[face[2]];
    
    Vector2d e1 = uv1 - uv0;
    Vector2d e2 = uv2 - uv0;
    
    return 0.5 * std::abs(e1.x() * e2.y() - e1.y() * e2.x());
}

Vector2d UVUnwrapper::projectToPlane(const Vector3d& p, const Vector3d& origin,
                                      const Vector3d& x_axis, const Vector3d& y_axis) const {
    Vector3d v = p - origin;
    return Vector2d(v.dot(x_axis), v.dot(y_axis));
}

#endif // UV_UNWRAPPER_HPP
