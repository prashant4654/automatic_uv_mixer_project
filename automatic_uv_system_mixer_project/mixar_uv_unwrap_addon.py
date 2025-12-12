"""
Mixar UV Unwrap - Blender Add-on
Complete implementation with caching, UI, and live preview
"""

bl_info = {
    "name": "Mixar UV Unwrap",
    "author": "Mixar Team",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar > Mixar Tab",
    "description": "Automatic UV unwrapping with LSCM parameterization",
    "category": "UV",
}

import bpy
import bmesh
import hashlib
import tempfile
import subprocess
import os
from pathlib import Path
from typing import Dict, Optional, List

# ============================================================================
# Cache System
# ============================================================================

class UVUnwrapCache:
    """Cache UV unwrap results"""
    
    cache: Dict = {}
    
    @staticmethod
    def get_mesh_hash(obj: bpy.types.Object) -> str:
        """Compute hash of mesh geometry"""
        mesh = obj.data
        
        # Hash vertex positions and face topology
        vert_data = []
        for v in mesh.vertices:
            vert_data.extend([round(v.co.x, 6), round(v.co.y, 6), round(v.co.z, 6)])
        
        face_data = []
        for poly in mesh.polygons:
            face_data.extend(sorted(poly.vertices))
        
        data_str = str(vert_data) + str(face_data)
        return hashlib.md5(data_str.encode()).hexdigest()
    
    @classmethod
    def get(cls, obj: bpy.types.Object) -> Optional[Dict]:
        """Retrieve cached result"""
        mesh_hash = cls.get_mesh_hash(obj)
        return cls.cache.get(mesh_hash)
    
    @classmethod
    def store(cls, obj: bpy.types.Object, uv_coords: List, quality: Dict):
        """Store result in cache"""
        import time
        mesh_hash = cls.get_mesh_hash(obj)
        cls.cache[mesh_hash] = {
            'uv_coords': uv_coords,
            'quality': quality,
            'timestamp': time.time()
        }
    
    @classmethod
    def clear(cls):
        """Clear cache"""
        cls.cache.clear()


# ============================================================================
# Mesh I/O
# ============================================================================

class MeshExporter:
    """Export/import mesh data"""
    
    @staticmethod
    def export_to_obj(obj: bpy.types.Object, filepath: Path):
        """Export mesh to OBJ"""
        mesh = obj.data
        
        with open(filepath, 'w') as f:
            # Vertices
            for v in mesh.vertices:
                f.write(f"v {v.co.x} {v.co.y} {v.co.z}\n")
            
            # Faces
            for poly in mesh.polygons:
                indices = ' '.join([str(v+1) for v in poly.vertices])
                f.write(f"f {indices}\n")
    
    @staticmethod
    def import_uv_from_obj(filepath: Path) -> List:
        """Import UV coordinates from OBJ"""
        uv_coords = []
        
        with open(filepath, 'r') as f:
            for line in f:
                if line.startswith('vt '):
                    parts = line.split()
                    u, v = float(parts[1]), float(parts[2])
                    uv_coords.append((u, v))
        
        return uv_coords
    
    @staticmethod
    def apply_uv_to_mesh(obj: bpy.types.Object, uv_coords: List):
        """Apply UV coordinates to mesh"""
        mesh = obj.data
        
        # Ensure UV layer exists
        if not mesh.uv_layers:
            mesh.uv_layers.new(name="UVMap")
        
        uv_layer = mesh.uv_layers.active.data
        
        # Apply UVs
        for poly in mesh.polygons:
            for loop_idx in poly.loop_indices:
                loop = mesh.loops[loop_idx]
                vert_idx = loop.vertex_index
                
                if vert_idx < len(uv_coords):
                    uv_layer[loop_idx].uv = uv_coords[vert_idx]
        
        mesh.update()


# ============================================================================
# UV Unwrap Engine
# ============================================================================

class UVUnwrapEngine:
    """Interface to C++ unwrapper"""
    
    def __init__(self, executable_path: Optional[Path] = None):
        if executable_path is None:
            # Try to find unwrapper in common locations
            search_paths = [
                Path.home() / "mixar-uv-unwrap-assignment" / "build" / "unwrapper",
                Path(__file__).parent / "unwrapper",
                Path.cwd() / "unwrapper",
            ]
            
            for path in search_paths:
                if path.exists():
                    self.executable = path
                    break
            else:
                # Default fallback
                self.executable = Path("unwrapper")
        else:
            self.executable = executable_path
    
    def unwrap(self, obj: bpy.types.Object, 
               seam_angle: float = 60.0,
               margin: float = 0.02) -> Dict:
        """
        Call unwrapper on mesh
        
        Returns:
            {
                'success': bool,
                'uv_coords': list,
                'quality': dict,
                'error': str (if failed)
            }
        """
        # Create temp files
        input_fd, input_path = tempfile.mkstemp(suffix='.obj')
        output_fd, output_path = tempfile.mkstemp(suffix='.obj')
        
        try:
            os.close(input_fd)
            os.close(output_fd)
            
            input_path = Path(input_path)
            output_path = Path(output_path)
            
            # Export mesh
            MeshExporter.export_to_obj(obj, input_path)
            
            # Call unwrapper
            cmd = [
                str(self.executable),
                str(input_path),
                str(output_path),
                f"--seam-angle={seam_angle}",
                f"--margin={margin}"
            ]
            
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30
            )
            
            if result.returncode != 0:
                return {
                    'success': False,
                    'error': result.stderr or "Unwrapper failed"
                }
            
            # Import UVs
            uv_coords = MeshExporter.import_uv_from_obj(output_path)
            
            # Parse quality metrics
            quality = self._parse_quality(result.stdout)
            
            return {
                'success': True,
                'uv_coords': uv_coords,
                'quality': quality
            }
        
        except FileNotFoundError:
            return {
                'success': False,
                'error': f"Unwrapper executable not found: {self.executable}"
            }
        except subprocess.TimeoutExpired:
            return {
                'success': False,
                'error': "Unwrapper timed out"
            }
        except Exception as e:
            return {
                'success': False,
                'error': str(e)
            }
        
        finally:
            # Cleanup
            try:
                input_path.unlink(missing_ok=True)
                output_path.unlink(missing_ok=True)
            except:
                pass
    
    def _parse_quality(self, stdout: str) -> Dict:
        """Parse quality metrics from output"""
        quality = {}
        
        for line in stdout.split('\n'):
            if 'Stretch:' in line:
                try:
                    quality['stretch'] = float(line.split(':')[1].strip())
                except:
                    pass
            elif 'Coverage:' in line:
                try:
                    quality['coverage'] = float(line.split(':')[1].strip())
                except:
                    pass
        
        return quality


# ============================================================================
# Operators
# ============================================================================

class MIXAR_OT_auto_unwrap(bpy.types.Operator):
    """Automatically unwrap mesh using LSCM"""
    bl_idname = "uv.mixar_auto_unwrap"
    bl_label = "Auto Unwrap"
    bl_options = {'REGISTER', 'UNDO'}
    
    @classmethod
    def poll(cls, context):
        return (context.active_object is not None and 
                context.active_object.type == 'MESH')
    
    def execute(self, context):
        obj = context.active_object
        props = context.scene.mixar_uv_props
        
        # Check cache
        if props.use_cache:
            cached = UVUnwrapCache.get(obj)
            if cached is not None:
                self.report({'INFO'}, "Using cached UV unwrap")
                MeshExporter.apply_uv_to_mesh(obj, cached['uv_coords'])
                return {'FINISHED'}
        
        # Run unwrapper
        self.report({'INFO'}, "Running UV unwrapper...")
        
        engine = UVUnwrapEngine()
        result = engine.unwrap(
            obj,
            seam_angle=props.seam_angle,
            margin=props.island_margin
        )
        
        if not result['success']:
            error = result.get('error', 'Unknown error')
            self.report({'ERROR'}, f"Unwrap failed: {error}")
            return {'CANCELLED'}
        
        # Apply UVs
        MeshExporter.apply_uv_to_mesh(obj, result['uv_coords'])
        
        # Cache result
        if props.use_cache:
            UVUnwrapCache.store(obj, result['uv_coords'], result['quality'])
        
        # Report quality
        quality = result.get('quality', {})
        if quality:
            stretch = quality.get('stretch', 0)
            coverage = quality.get('coverage', 0)
            self.report({'INFO'}, 
                       f"Unwrap complete - Stretch: {stretch:.3f}, Coverage: {coverage:.3f}")
        else:
            self.report({'INFO'}, "Unwrap complete")
        
        return {'FINISHED'}


class MIXAR_OT_clear_cache(bpy.types.Operator):
    """Clear UV unwrap cache"""
    bl_idname = "uv.mixar_clear_cache"
    bl_label = "Clear Cache"
    
    def execute(self, context):
        UVUnwrapCache.clear()
        self.report({'INFO'}, f"Cache cleared")
        return {'FINISHED'}


class MIXAR_OT_mark_seam(bpy.types.Operator):
    """Mark selected edges as UV seams"""
    bl_idname = "uv.mixar_mark_seam"
    bl_label = "Mark Seam"
    bl_options = {'REGISTER', 'UNDO'}
    
    @classmethod
    def poll(cls, context):
        return (context.active_object is not None and 
                context.active_object.type == 'MESH' and
                context.mode == 'EDIT_MESH')
    
    def execute(self, context):
        obj = context.active_object
        mesh = obj.data
        
        bm = bmesh.from_edit_mesh(mesh)
        
        count = 0
        for edge in bm.edges:
            if edge.select:
                edge.seam = True
                count += 1
        
        bmesh.update_edit_mesh(mesh)
        
        self.report({'INFO'}, f"Marked {count} edges as seams")
        return {'FINISHED'}


class MIXAR_OT_clear_seams(bpy.types.Operator):
    """Clear all UV seams"""
    bl_idname = "uv.mixar_clear_seams"
    bl_label = "Clear Seams"
    bl_options = {'REGISTER', 'UNDO'}
    
    @classmethod
    def poll(cls, context):
        return (context.active_object is not None and 
                context.active_object.type == 'MESH')
    
    def execute(self, context):
        obj = context.active_object
        mesh = obj.data
        
        if context.mode == 'EDIT_MESH':
            bm = bmesh.from_edit_mesh(mesh)
            for edge in bm.edges:
                edge.seam = False
            bmesh.update_edit_mesh(mesh)
        else:
            for edge in mesh.edges:
                edge.use_seam = False
        
        self.report({'INFO'}, "Seams cleared")
        return {'FINISHED'}


class MIXAR_OT_set_unwrapper_path(bpy.types.Operator):
    """Set path to unwrapper executable"""
    bl_idname = "uv.mixar_set_unwrapper_path"
    bl_label = "Set Unwrapper Path"
    
    filepath: bpy.props.StringProperty(subtype='FILE_PATH')
    
    def execute(self, context):
        props = context.scene.mixar_uv_props
        props.unwrapper_path = self.filepath
        self.report({'INFO'}, f"Unwrapper path set to: {self.filepath}")
        return {'FINISHED'}
    
    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}


# ============================================================================
# Properties
# ============================================================================

class MixarUVProperties(bpy.types.PropertyGroup):
    """Properties for Mixar UV Unwrap"""
    
    seam_angle: bpy.props.FloatProperty(
        name="Seam Angle",
        description="Angle threshold for seam detection (degrees)",
        default=60.0,
        min=0.0,
        max=180.0,
        update=lambda self, context: update_live_preview(self, context)
    )
    
    island_margin: bpy.props.FloatProperty(
        name="Island Margin",
        description="Margin between UV islands",
        default=0.02,
        min=0.0,
        max=0.1,
        precision=3,
        update=lambda self, context: update_live_preview(self, context)
    )
    
    use_cache: bpy.props.BoolProperty(
        name="Use Cache",
        description="Cache results for faster re-application",
        default=True
    )
    
    live_preview: bpy.props.BoolProperty(
        name="Live Preview",
        description="Update UVs in real-time",
        default=False
    )
    
    unwrapper_path: bpy.props.StringProperty(
        name="Unwrapper Path",
        description="Path to unwrapper executable",
        default="",
        subtype='FILE_PATH'
    )


def update_live_preview(self, context):
    """Update preview when parameters change"""
    if self.live_preview and context.active_object:
        bpy.ops.uv.mixar_auto_unwrap()


# ============================================================================
# UI Panel
# ============================================================================

class MIXAR_PT_unwrap_panel(bpy.types.Panel):
    """Main UV Unwrap panel"""
    bl_label = "Mixar UV Unwrap"
    bl_idname = "MIXAR_PT_unwrap_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Mixar'
    
    def draw(self, context):
        layout = self.layout
        props = context.scene.mixar_uv_props
        
        # Main unwrap button
        row = layout.row()
        row.scale_y = 1.5
        row.operator("uv.mixar_auto_unwrap", icon='UV', text="Auto Unwrap")
        
        layout.separator()
        
        # Parameters
        box = layout.box()
        box.label(text="Parameters", icon='SETTINGS')
        box.prop(props, "seam_angle", slider=True)
        box.prop(props, "island_margin", slider=True)
        
        layout.separator()
        
        # Options
        box = layout.box()
        box.label(text="Options", icon='PREFERENCES')
        box.prop(props, "use_cache")
        box.prop(props, "live_preview")
        
        layout.separator()
        
        # Seam editing
        box = layout.box()
        box.label(text="Seam Editing", icon='EDGESEL')
        
        col = box.column(align=True)
        col.operator("uv.mixar_mark_seam", icon='ADD')
        col.operator("uv.mixar_clear_seams", icon='X')
        
        layout.separator()
        
        # Cache management
        row = layout.row()
        row.operator("uv.mixar_clear_cache", icon='TRASH')
        
        # Quality metrics
        obj = context.active_object
        if obj and obj.type == 'MESH':
            cached = UVUnwrapCache.get(obj)
            if cached and cached.get('quality'):
                layout.separator()
                box = layout.box()
                box.label(text="Quality Metrics", icon='INFO')
                
                quality = cached['quality']
                
                col = box.column(align=True)
                if 'stretch' in quality:
                    col.label(text=f"Stretch: {quality['stretch']:.3f}")
                if 'coverage' in quality:
                    col.label(text=f"Coverage: {quality['coverage']:.3f}")
        
        # Settings
        layout.separator()
        box = layout.box()
        box.label(text="Advanced", icon='TOOL_SETTINGS')
        box.operator("uv.mixar_set_unwrapper_path", icon='FILEBROWSER')


# ============================================================================
# Registration
# ============================================================================

classes = (
    MixarUVProperties,
    MIXAR_OT_auto_unwrap,
    MIXAR_OT_clear_cache,
    MIXAR_OT_mark_seam,
    MIXAR_OT_clear_seams,
    MIXAR_OT_set_unwrapper_path,
    MIXAR_PT_unwrap_panel,
)

def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    
    bpy.types.Scene.mixar_uv_props = bpy.props.PointerProperty(
        type=MixarUVProperties
    )
    
    print("Mixar UV Unwrap add-on registered")

def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    
    del bpy.types.Scene.mixar_uv_props
    
    print("Mixar UV Unwrap add-on unregistered")

if __name__ == "__main__":
    register()
