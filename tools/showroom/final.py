# -- outdir part parts samples : 60 fps film, every other frame first, then the rest; what exists already is kept
import bpy,sys,os,time; ROOT=os.environ['TAMBORA_ROOT']; sys.path[:0]=[ROOT+'/addon']; os.environ.setdefault('TAMBORA_CACHE',ROOT+'/.cache/pipelines'); os.environ.setdefault('TAMBORA_LIB',ROOT+'/build/tambora.so')
import tambora; tambora.register(); sc=bpy.context.scene; r=sc.render; r.engine='TAMBORA'; D,part,parts,spp=sys.argv[sys.argv.index('--')+1:][:4]; part,parts=int(part),int(parts); T=sc.tambora; T.tier='FULL'; T.samples=int(spp); T.animation='FRAMES'
r.resolution_percentage=100; r.use_persistent_data=True; r.image_settings.file_format='PNG'; r.image_settings.color_mode='RGB'; r.image_settings.compression=30
fr=[f for f in range(1,sc.frame_end+1,2)]+[f for f in range(2,sc.frame_end+1,2)]; fr=[int(x) for x in os.environ['FRAMES'].split(',')] if os.environ.get('FRAMES') else fr
cams=sorted((m.frame,m.camera) for m in sc.timeline_markers if m.camera)
for f in fr[part::parts]:
    out=f'{D}/f_{f:04d}.png'
    if os.path.exists(out): continue
    t=time.time(); sc.camera=[c for g,c in cams if g<=f][-1]; sc.frame_set(f); r.filepath=f'{D}/tmp{part}.png'; bpy.ops.render.render(write_still=True); os.replace(r.filepath,out); print('FINAL',f,round(time.time()-t,2),flush=True)
print('DONE part',part,flush=True)
