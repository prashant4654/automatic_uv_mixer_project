#!/usr/bin/env python3
"""
UV Unwrap Batch Processor
Complete implementation with quality metrics and multi-threading
"""

import argparse
import numpy as np
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Tuple, Optional
import subprocess
import json
import time
import sys

class QualityMetrics:
    """Compute UV unwrapping quality metrics"""
    
    @staticmethod
    def compute_stretch(vertices_3d: np.ndarray, 
                       vertices_uv: np.ndarray, 
                       faces: np.ndarray) -> float:
        """
        Compute L∞ stretch metric
        
        Returns maximum singular value ratio across all triangles
        """
        max_stretch = 0.0
        
        for face in faces:
            if len(face) != 3:
                continue
                
            # 3D coordinates
            p0_3d, p1_3d, p2_3d = vertices_3d[face]
            e1_3d = p1_3d - p0_3d
            e2_3d = p2_3d - p0_3d
            
            # UV coordinates
            p0_uv, p1_uv, p2_uv = vertices_uv[face]
            e1_uv = p1_uv - p0_uv
            e2_uv = p2_uv - p0_uv
            
            # Compute Jacobian approximation
            len_3d_max = max(np.linalg.norm(e1_3d), np.linalg.norm(e2_3d))
            len_uv_max = max(np.linalg.norm(e1_uv), np.linalg.norm(e2_uv))
            
            if len_3d_max > 1e-10:
                stretch = len_uv_max / len_3d_max
                max_stretch = max(max_stretch, stretch)
        
        return max_stretch
    
    @staticmethod
    def compute_area_distortion(vertices_3d: np.ndarray,
                               vertices_uv: np.ndarray,
                               faces: np.ndarray) -> float:
        """
        Compute average area distortion
        """
        total_distortion = 0.0
        count = 0
        
        for face in faces:
            if len(face) != 3:
                continue
                
            # 3D area
            p0_3d, p1_3d, p2_3d = vertices_3d[face]
            e1_3d = p1_3d - p0_3d
            e2_3d = p2_3d - p0_3d
            area_3d = 0.5 * np.linalg.norm(np.cross(e1_3d, e2_3d))
            
            # UV area
            p0_uv, p1_uv, p2_uv = vertices_uv[face]
            e1_uv = p1_uv - p0_uv
            e2_uv = p2_uv - p0_uv
            area_uv = 0.5 * abs(e1_uv[0] * e2_uv[1] - e1_uv[1] * e2_uv[0])
            
            if area_3d > 1e-10:
                distortion = abs(area_uv - area_3d) / area_3d
                total_distortion += distortion
                count += 1
        
        return total_distortion / count if count > 0 else 0.0
    
    @staticmethod
    def compute_angle_distortion(vertices_3d: np.ndarray,
                                vertices_uv: np.ndarray,
                                faces: np.ndarray) -> float:
        """
        Compute average angle distortion (degrees)
        """
        total_distortion = 0.0
        count = 0
        
        for face in faces:
            if len(face) != 3:
                continue
                
            for i in range(3):
                # 3D angle at vertex i
                v1_3d = vertices_3d[face[(i+1)%3]] - vertices_3d[face[i]]
                v2_3d = vertices_3d[face[(i+2)%3]] - vertices_3d[face[i]]
                
                norm1_3d = np.linalg.norm(v1_3d)
                norm2_3d = np.linalg.norm(v2_3d)
                
                if norm1_3d < 1e-10 or norm2_3d < 1e-10:
                    continue
                
                cos_angle_3d = np.dot(v1_3d, v2_3d) / (norm1_3d * norm2_3d)
                cos_angle_3d = np.clip(cos_angle_3d, -1, 1)
                angle_3d = np.arccos(cos_angle_3d)
                
                # UV angle at vertex i
                v1_uv = vertices_uv[face[(i+1)%3]] - vertices_uv[face[i]]
                v2_uv = vertices_uv[face[(i+2)%3]] - vertices_uv[face[i]]
                
                norm1_uv = np.linalg.norm(v1_uv)
                norm2_uv = np.linalg.norm(v2_uv)
                
                if norm1_uv < 1e-10 or norm2_uv < 1e-10:
                    continue
                
                cos_angle_uv = np.dot(v1_uv, v2_uv) / (norm1_uv * norm2_uv)
                cos_angle_uv = np.clip(cos_angle_uv, -1, 1)
                angle_uv = np.arccos(cos_angle_uv)
                
                # Distortion
                distortion = abs(angle_3d - angle_uv)
                total_distortion += distortion
                count += 1
        
        return np.degrees(total_distortion / count) if count > 0 else 0.0
    
    @staticmethod
    def compute_uv_coverage(vertices_uv: np.ndarray, faces: np.ndarray) -> float:
        """
        Compute UV space coverage
        """
        total_area = 0.0
        
        for face in faces:
            if len(face) != 3:
                continue
                
            p0, p1, p2 = vertices_uv[face]
            e1 = p1 - p0
            e2 = p2 - p0
            area = 0.5 * abs(e1[0] * e2[1] - e1[1] * e2[0])
            total_area += area
        
        return min(total_area, 1.0)
    
    @classmethod
    def compute_all(cls, mesh_3d: Dict, mesh_uv: Dict) -> Dict[str, float]:
        """Compute all quality metrics"""
        vertices_3d = np.array(mesh_3d['vertices'])
        
        # Extract UV coordinates (handle both 2D and 3D)
        uv_verts = np.array(mesh_uv['uv'])
        if uv_verts.shape[1] > 2:
            vertices_uv = uv_verts[:, :2]
        else:
            vertices_uv = uv_verts
        
        faces = np.array(mesh_3d['faces'])
        
        return {
            'stretch': cls.compute_stretch(vertices_3d, vertices_uv, faces),
            'area_distortion': cls.compute_area_distortion(vertices_3d, vertices_uv, faces),
            'angle_distortion': cls.compute_angle_distortion(vertices_3d, vertices_uv, faces),
            'uv_coverage': cls.compute_uv_coverage(vertices_uv, faces)
        }


class MeshLoader:
    """Load and save OBJ files"""
    
    @staticmethod
    def load_obj(filepath: Path) -> Dict:
        """Load OBJ file"""
        vertices = []
        uv_coords = []
        faces = []
        
        with open(filepath, 'r') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                
                parts = line.split()
                if not parts:
                    continue
                
                if parts[0] == 'v':
                    # Vertex
                    coords = [float(x) for x in parts[1:4]]
                    vertices.append(coords)
                    
                elif parts[0] == 'vt':
                    # UV coordinate
                    uv = [float(x) for x in parts[1:3]]
                    uv_coords.append(uv)
                    
                elif parts[0] == 'f':
                    # Face - handle v, v/vt, v/vt/vn formats
                    indices = []
                    for token in parts[1:]:
                        # Split by '/' and take first index
                        idx_str = token.split('/')[0]
                        idx = int(idx_str) - 1  # OBJ is 1-indexed
                        indices.append(idx)
                    
                    # Triangulate if quad or polygon
                    if len(indices) >= 3:
                        for i in range(1, len(indices) - 1):
                            faces.append([indices[0], indices[i], indices[i+1]])
        
        result = {
            'vertices': vertices,
            'faces': faces
        }
        
        if uv_coords:
            result['uv'] = uv_coords
        
        return result
    
    @staticmethod
    def save_obj(filepath: Path, mesh: Dict):
        """Save mesh to OBJ file"""
        with open(filepath, 'w') as f:
            # Write vertices
            for v in mesh['vertices']:
                f.write(f"v {v[0]} {v[1]} {v[2]}\n")
            
            # Write UVs
            if 'uv' in mesh:
                for uv in mesh['uv']:
                    f.write(f"vt {uv[0]} {uv[1]}\n")
            
            # Write faces
            for face in mesh['faces']:
                if 'uv' in mesh:
                    face_str = ' '.join([f"{v+1}/{v+1}" for v in face])
                else:
                    face_str = ' '.join([f"{v+1}" for v in face])
                f.write(f"f {face_str}\n")


class UVUnwrapProcessor:
    """Batch processor for UV unwrapping"""
    
    def __init__(self, unwrapper_path: Path, num_threads: int = 4):
        self.unwrapper_path = Path(unwrapper_path)
        self.num_threads = num_threads
        
        if not self.unwrapper_path.exists():
            raise FileNotFoundError(f"Unwrapper not found: {self.unwrapper_path}")
    
    def process_single(self, input_path: Path, output_path: Path,
                      compute_metrics: bool = True,
                      seam_angle: float = 60.0,
                      margin: float = 0.02) -> Dict:
        """Process a single mesh file"""
        start_time = time.time()
        
        try:
            # Load input mesh
            mesh_3d = MeshLoader.load_obj(input_path)
            
            # Call C++ unwrapper
            cmd = [
                str(self.unwrapper_path),
                str(input_path),
                str(output_path),
                f"--seam-angle={seam_angle}",
                f"--margin={margin}"
            ]
            
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=60
            )
            
            if result.returncode != 0:
                return {
                    'status': 'failed',
                    'error': result.stderr,
                    'time': time.time() - start_time
                }
            
            # Load output mesh with UVs
            mesh_uv = MeshLoader.load_obj(output_path)
            
            # Compute metrics
            metrics = {}
            if compute_metrics and 'uv' in mesh_uv:
                metrics = QualityMetrics.compute_all(mesh_3d, mesh_uv)
            
            return {
                'status': 'success',
                'metrics': metrics,
                'time': time.time() - start_time,
                'input': str(input_path),
                'output': str(output_path)
            }
        
        except Exception as e:
            return {
                'status': 'failed',
                'error': str(e),
                'time': time.time() - start_time,
                'input': str(input_path)
            }
    
    def process_batch(self, input_dir: Path, output_dir: Path,
                     verbose: bool = False,
                     seam_angle: float = 60.0,
                     margin: float = 0.02) -> List[Dict]:
        """Process all meshes in directory"""
        output_dir.mkdir(parents=True, exist_ok=True)
        
        # Find all OBJ files
        input_files = list(input_dir.glob('*.obj'))
        
        if not input_files:
            print(f"No OBJ files found in {input_dir}")
            return []
        
        if verbose:
            print(f"Found {len(input_files)} meshes to process")
            print(f"Using {self.num_threads} threads")
            print(f"Parameters: seam_angle={seam_angle}°, margin={margin}")
            print()
        
        results = []
        
        # Process in parallel
        with ThreadPoolExecutor(max_workers=self.num_threads) as executor:
            # Submit all tasks
            future_to_file = {
                executor.submit(
                    self.process_single,
                    input_file,
                    output_dir / input_file.name,
                    True,
                    seam_angle,
                    margin
                ): input_file
                for input_file in input_files
            }
            
            # Collect results
            for future in as_completed(future_to_file):
                input_file = future_to_file[future]
                try:
                    result = future.result()
                    results.append(result)
                    
                    if verbose:
                        status = result['status']
                        time_taken = result['time']
                        
                        if status == 'success':
                            print(f"✓ {input_file.name}: {status} ({time_taken:.2f}s)")
                            
                            if result.get('metrics'):
                                m = result['metrics']
                                print(f"  Stretch: {m['stretch']:.3f}, "
                                      f"Coverage: {m['uv_coverage']:.3f}, "
                                      f"Area distortion: {m['area_distortion']:.3f}")
                        else:
                            print(f"✗ {input_file.name}: {status}")
                            if 'error' in result:
                                print(f"  Error: {result['error'][:100]}")
                
                except Exception as e:
                    if verbose:
                        print(f"✗ {input_file.name}: Exception - {str(e)}")
                    results.append({
                        'status': 'failed',
                        'error': str(e),
                        'input': str(input_file)
                    })
        
        return results


def main():
    parser = argparse.ArgumentParser(
        description='UV Unwrap Batch Processor',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Process single mesh
  python unwrap_processor.py mesh.obj --output output.obj
  
  # Batch process directory
  python unwrap_processor.py --batch input_dir/ --output output_dir/ --threads 4
  
  # With custom parameters
  python unwrap_processor.py mesh.obj --output output.obj --seam-angle 45 --margin 0.03
        """
    )
    
    parser.add_argument(
        'input',
        type=Path,
        help='Input mesh file or directory (with --batch)'
    )
    
    parser.add_argument(
        '--output', '-o',
        type=Path,
        required=True,
        help='Output file or directory'
    )
    
    parser.add_argument(
        '--batch',
        action='store_true',
        help='Process all meshes in input directory'
    )
    
    parser.add_argument(
        '--threads', '-t',
        type=int,
        default=4,
        help='Number of threads for batch processing (default: 4)'
    )
    
    parser.add_argument(
        '--metrics',
        action='store_true',
        help='Compute quality metrics'
    )
    
    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        help='Verbose output'
    )
    
    parser.add_argument(
        '--unwrapper',
        type=Path,
        default=Path('./unwrapper'),
        help='Path to C++ unwrapper executable (default: ./unwrapper)'
    )
    
    parser.add_argument(
        '--seam-angle',
        type=float,
        default=60.0,
        help='Seam detection angle threshold in degrees (default: 60)'
    )
    
    parser.add_argument(
        '--margin',
        type=float,
        default=0.02,
        help='Island margin (default: 0.02)'
    )
    
    args = parser.parse_args()
    
    # Validate unwrapper exists
    if not args.unwrapper.exists():
        print(f"Error: Unwrapper not found at {args.unwrapper}")
        print("Please build the C++ unwrapper first or specify correct path with --unwrapper")
        return 1
    
    # Create processor
    try:
        processor = UVUnwrapProcessor(args.unwrapper, args.threads)
    except FileNotFoundError as e:
        print(f"Error: {e}")
        return 1
    
    # Process
    if args.batch:
        # Batch processing
        if not args.input.is_dir():
            print(f"Error: {args.input} is not a directory")
            return 1
        
        results = processor.process_batch(
            args.input,
            args.output,
            args.verbose,
            args.seam_angle,
            args.margin
        )
        
        # Print summary
        print(f"\n{'='*60}")
        print(f"Batch Processing Summary")
        print(f"{'='*60}")
        
        successful = sum(1 for r in results if r['status'] == 'success')
        total = len(results)
        
        print(f"Processed: {total} meshes")
        print(f"Successful: {successful}/{total} ({100*successful/total:.1f}%)")
        
        if args.metrics or args.verbose:
            successful_results = [r for r in results if r['status'] == 'success' and r.get('metrics')]
            
            if successful_results:
                avg_stretch = np.mean([r['metrics']['stretch'] for r in successful_results])
                avg_coverage = np.mean([r['metrics']['uv_coverage'] for r in successful_results])
                avg_area_dist = np.mean([r['metrics']['area_distortion'] for r in successful_results])
                avg_angle_dist = np.mean([r['metrics']['angle_distortion'] for r in successful_results])
                
                print(f"\nAverage Quality Metrics:")
                print(f"  Stretch: {avg_stretch:.3f}")
                print(f"  Coverage: {avg_coverage:.3f}")
                print(f"  Area Distortion: {avg_area_dist:.3f}")
                print(f"  Angle Distortion: {avg_angle_dist:.2f}°")
        
        # Save results to JSON
        results_file = args.output / 'results.json'
        with open(results_file, 'w') as f:
            json.dump(results, f, indent=2)
        
        print(f"\nDetailed results saved to: {results_file}")
    
    else:
        # Single mesh processing
        if not args.input.is_file():
            print(f"Error: {args.input} is not a file")
            return 1
        
        result = processor.process_single(
            args.input,
            args.output,
            args.metrics or args.verbose,
            args.seam_angle,
            args.margin
        )
        
        print(f"Status: {result['status']}")
        print(f"Time: {result['time']:.2f}s")
        
        if result['status'] == 'success':
            print(f"Output: {result['output']}")
            
            if result.get('metrics'):
                print("\nQuality Metrics:")
                for key, value in result['metrics'].items():
                    if key == 'angle_distortion':
                        print(f"  {key}: {value:.2f}°")
                    else:
                        print(f"  {key}: {value:.4f}")
        else:
            print(f"Error: {result.get('error', 'Unknown error')}")
            return 1
    
    return 0


if __name__ == '__main__':
    sys.exit(main())
