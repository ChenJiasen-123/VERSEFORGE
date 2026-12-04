"""Fit a real facial topology to the recorded robot; bake geometry for runtime.

Face X/Y come from the frontal capture. A rigid multi-view fit supplies depth
constraints, regularized by canonical topology. Neither is a surface scan.
No photo is uploaded by this build.
"""
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

ROOT=Path(__file__).resolve().parents[2]
BUILD=ROOT/'var/simulator-comparison/face-build'
OUT=ROOT/'performance/preview_web'
OVAL=[10,338,297,332,284,251,389,356,454,323,361,288,397,365,379,378,400,377,152,148,176,149,150,136,172,58,132,93,234,127,162,21,54,103,67,109]
EYES=[[33,7,163,144,145,153,154,155,133,173,157,158,159,160,161,246],
      [263,249,390,373,374,380,381,382,362,398,384,385,386,387,388,466]]
BROWS=[[70,63,105,66,107],[336,296,334,293,300]]
BROW_LOWER=[[46,53,52,65,55],[285,295,282,283,276]]
LIP_OUTER=[61,185,40,39,37,0,267,269,270,409,291,375,321,405,314,17,84,181,91,146]
LIP_INNER=[78,191,80,81,82,13,312,311,310,415,308,324,318,402,317,14,87,178,88,95]


def inside(point,polygon):
    x,y=point;result=False
    for a,b in zip(polygon,polygon[1:]+polygon[:1]):
        if (a[1]>y)!=(b[1]>y) and x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]:result=not result
    return result


def component(points,triangles,uv=None):
    return {'points':np.array(points).round(7).tolist(),'triangles':triangles,
            'uv':np.array(uv if uv is not None else [to_uv(p) for p in points]).round(7).tolist()}


def to_uv(p):
    x=(p[0]-.014)*352.56+344.5;y=838-(1.075+p[1])*352.56
    u,v=(x-240)/200,1-(y-285)/210
    if len(p)>2 and p[2]<-.008:
        t=max(0.,min(1.,(-p[2]-.008)/.024))
        w=t*t*(3.-2.*t)
        u=u*(1.-w)+.04*w
        v=v*(1.-w)+.96*w
    return [u,v]


def srgb_color(color):
    values=np.array(color)/255
    return np.where(values<=.04045,values/12.92,((values+.055)/1.055)**2.4).tolist()


def blend_rim_edit(points,triangles,rim,target):
    """Propagate a cartilage-rim edit through the surrounding surface.

    The cut boundary and a distant untouched ring are Dirichlet constraints.
    A uniform graph Laplacian avoids moving one narrow rim against fixed skin.
    """
    neighbors={}
    for a,b,c in triangles:
        for u,v in [(a,b),(b,c),(c,a)]:
            neighbors.setdefault(u,set()).add(v);neighbors.setdefault(v,set()).add(u)
    distance={int(i):0 for i in rim};frontier=set(distance)
    for depth in range(1,10):
        following={j for i in frontier for j in neighbors.get(i,[]) if j not in distance}
        distance.update({j:depth for j in following});frontier=following
    unknown=[i for i,d in distance.items() if 0<d<9];lookup={i:k for k,i in enumerate(unknown)}
    boundary={int(i):q-points[i] for i,q in zip(rim,target)}
    matrix=np.eye(len(unknown));rhs=np.zeros((len(unknown),3))
    for i,row in lookup.items():
        adjacent=neighbors[i];weight=1/len(adjacent)
        for j in adjacent:
            if j in lookup:matrix[row,lookup[j]]-=weight
            elif j in boundary:rhs[row]+=weight*boundary[j]
    if unknown:points[unknown]+=np.linalg.solve(matrix,rhs)
    points[rim]=target


def sculpt_ear(sign):
    """Closed cartilage shell, approximately fitted to the recorded ear outline.

    Depth and folds are sculpted estimates, not measured internal anatomy.
    The local plane flares laterally and backwards from the temporal attachment.
    """
    segments=64;levels=32
    plane=[];rings=[]
    for row in range(levels+1):
        radius=row/levels;ring=[]
        for col in range(1 if row==0 else segments):
            theta=col/segments*2*math.pi
            u=radius*(.026*math.cos(theta)*(1+.10*math.sin(theta))+.003*math.sin(theta))
            v=radius*.049*math.sin(theta)
            ring.append(len(plane));plane.append([u,v,radius])
        rings.append(ring)
    uv=np.array(plane);u,v,r=uv.T
    front=.002+.008*np.exp(-((r-.84)/.105)**2)
    front-=.008*np.exp(-((u+.005)/.014)**2-((v+.002)/.022)**2)
    def ridge(control):
        distance=np.full(len(uv),1.)
        for a,b in zip(control,control[1:]):
            a=np.array(a);b=np.array(b);ab=b-a
            t=np.clip(((uv[:,:2]-a)@ab)/(ab@ab),0,1)
            distance=np.minimum(distance,np.linalg.norm(uv[:,:2]-(a+t[:,None]*ab),axis=1))
        return .005*np.exp(-(distance/.0035)**2)
    front+=ridge([[-.004,-.031],[.006,-.013],[.008,.008],[.005,.027],[-.001,.039]])
    front+=ridge([[.008,.008],[-.002,.020],[-.012,.028]])
    front+=.009*np.exp(-((u+.017)/.005)**2-((v+.005)/.012)**2)
    front+=.004*np.exp(-((u+.006)/.009)**2-((v+.042)/.012)**2)
    back=-.012+.003*r*r
    origin=np.array([.014+sign*.163,.122,-.024])
    axis_u=np.array([sign*.48,0,-.88]);axis_n=np.array([sign*.88,0,.48])
    points=[]
    for height in [front,back]:
        points.extend((origin+u[:,None]*axis_u+v[:,None]*[0,1,0]+height[:,None]*axis_n).tolist())
    count=len(plane);triangles=[]
    # Local u,v winding corresponds to the outward normal for sign=+1.
    for layer in range(2):
        offset=layer*count
        for col in range(segments):triangles.append([offset,offset+rings[1][col],offset+rings[1][(col+1)%segments]])
        for row in range(2,levels+1):
            for col in range(segments):
                a=rings[row-1][col]+offset;b=rings[row-1][(col+1)%segments]+offset
                c=rings[row][col]+offset;d=rings[row][(col+1)%segments]+offset
                triangles.extend([[a,c,b],[b,c,d]])
        if layer:triangles[-(segments+(levels-1)*segments*2):]=[t[::-1] for t in triangles[-(segments+(levels-1)*segments*2):]]
    for col in range(segments):
        a=rings[-1][col];b=rings[-1][(col+1)%segments]
        triangles.extend([[a,a+count,b],[b,a+count,b+count]])
    if sign<0:triangles=[t[::-1] for t in triangles]
    return component(points,triangles)


def carve_nostrils(head,observations):
    points=np.array(head['points']);triangles=np.array(head['triangles']);kept=np.ones(len(triangles),bool);cavities=[]
    pixels=np.array([[to_uv(p)[0]*200,(1-to_uv(p)[1])*210] for p in points])
    centers=pixels[triangles].mean(axis=1)
    for nostril in observations['nostrils']:
        center=np.array(nostril['center']);radius=np.array(nostril['radius'])
        # Projection alone also selected the back of the skull, joining a
        # second hidden rim to the nose cavity. Restrict carving to the nose.
        removed=((((centers-center)/radius)**2).sum(axis=1)<1)&(points[triangles,2].mean(axis=1)>.12)
        if removed.sum()<2:raise ValueError('Nostril opening is not resolved in the actual mesh')
        edges={};directions={}
        for a,b,c in triangles[removed]:
            for edge in [(a,b),(b,c),(c,a)]:
                key=tuple(sorted(edge));edges[key]=edges.get(key,0)+1;directions[key]=edge
        boundary=[directions[edge] for edge,count in edges.items() if count==1]
        neighbors={}
        for a,b in boundary:
            neighbors.setdefault(a,[]).append(b);neighbors.setdefault(b,[]).append(a)
        if any(len(v)!=2 for v in neighbors.values()):raise ValueError('Nasal rim must be a single closed loop')
        indices=[boundary[0][0]];previous=None;current=indices[0]
        while True:
            following=next(i for i in neighbors[current] if i!=previous)
            if following==indices[0]:break
            indices.append(following);previous,current=current,following
        if len(indices)!=len(neighbors):raise ValueError('Disconnected nasal rim')
        rim_xy=points[indices,:2]
        following_xy=np.roll(rim_xy,-1,axis=0)
        if (rim_xy[:,0]*following_xy[:,1]-rim_xy[:,1]*following_xy[:,0]).sum()<0:indices.reverse()
        # Fit the loop by arclength. Independent radial projection folded short
        # concave rim edges back over their neighbors and inverted cavity fans.
        ring_pixels=pixels[indices];length=np.linalg.norm(np.roll(ring_pixels,-1,axis=0)-ring_pixels,axis=1)
        angle=-2*math.pi*np.r_[0,np.cumsum(length[:-1])]/length.sum()
        original_angle=np.arctan2((ring_pixels[:,1]-center[1])/radius[1],(ring_pixels[:,0]-center[0])/radius[0])
        angle+=np.angle(np.exp(1j*(original_angle-angle)).mean())
        # Estimate the smooth skin depth at the new XY positions. Carrying each
        # old rim Z to a different angle introduced corrugations in the nose.
        local=(pixels-center)/radius
        ring_distance=np.linalg.norm(local,axis=1)
        samples=(ring_distance>1)&(ring_distance<2.5)&(points[:,2]>.12)
        def design(xy):
            x,y=xy.T;return np.column_stack([np.ones(len(x)),x,y,x*x,x*y,y*y])
        coefficients=np.linalg.lstsq(design(local[samples]),points[samples,2],rcond=None)[0]
        target=points[indices].copy()
        for row,theta in enumerate(angle):
            x,y=center+radius*np.array([math.cos(theta),math.sin(theta)])
            target[row,0]=(x+240-344.5)/352.56+.014;target[row,1]=(838-(y+285))/352.56-1.075
        target_local=np.column_stack([np.cos(angle),np.sin(angle)])
        target[:,2]=np.clip(design(target_local)@coefficients,points[samples,2].min(),points[samples,2].max())
        blend_rim_edit(points,triangles[kept&~removed],indices,target)
        rim=points[indices];core=points[indices].mean(axis=0);core[2]-=.01
        cavity_points=[*rim.tolist(),core.tolist()];tip=len(rim)
        cavity=component(cavity_points,[[i,(i+1)%tip,tip] for i in range(tip)])
        cavity['colors']=[srgb_color([132,83,70]) for p in rim]+[srgb_color([40,22,20])]
        cavities.append(cavity);kept&=~removed
    head['triangles']=triangles[kept].tolist()
    head['points']=points.round(7).tolist()
    return cavities


def refine_nasal_patch(head):
    points=list(head['points']);triangles=head['triangles'];edges={}
    for a,b,c in triangles:
        for u,v in [(a,b),(b,c),(c,a)]:
            key=tuple(sorted((u,v)))
            if key in edges:continue
            midpoint=(np.array(points[u])+points[v])*.5;x,y=to_uv(midpoint);x*=200;y=(1-y)*210
            if 88<x<125 and 111<y<126:edges[key]=len(points);points.append(midpoint.tolist())
    refined=[]
    for a,b,c in triangles:
        m=edges.get(tuple(sorted((a,b))));n=edges.get(tuple(sorted((b,c))));p=edges.get(tuple(sorted((c,a))))
        count=sum(i is not None for i in [m,n,p])
        if count==0:refined.append([a,b,c])
        elif count==3:refined.extend([[a,m,p],[m,b,n],[p,n,c],[m,n,p]])
        elif count==1:
            if m is not None:refined.extend([[a,m,c],[m,b,c]])
            elif n is not None:refined.extend([[b,n,a],[n,c,a]])
            else:refined.extend([[c,p,b],[p,a,b]])
        elif p is None:refined.extend([[b,n,m],[a,m,c],[m,n,c]])
        elif m is None:refined.extend([[c,p,n],[b,n,a],[n,p,a]])
        else:refined.extend([[a,m,p],[c,p,b],[p,m,b]])
    result=component(points,refined)
    result['landmark_indices']=head['landmark_indices']
    return result


def smooth_head(parts,iterations=2):
    """Weld the scalp to the facial boundary, then use actual Loop subdivision."""
    points=[];triangles=[];lookup={};landmark_indices=None
    for part in parts:
        mapping=[]
        for point in part['points']:
            key=tuple(round(v,6) for v in point)
            if key not in lookup:lookup[key]=len(points);points.append(point)
            mapping.append(lookup[key])
        triangles.extend([[mapping[i] for i in tri] for tri in part['triangles']])
        if landmark_indices is None:landmark_indices=mapping
    # Welding the closed mouth corners can merge original facial landmarks.
    # Preserve their mapped indices, not the pre-weld landmark numbers.
    protected={landmark_indices[i] for i in LIP_OUTER+sum(EYES,[])+[4,5,6,168,195,197,152]}
    for _ in range(iterations):
        old=np.array(points);edges={};neighbors=[set() for p in points];boundaries=[set() for p in points]
        for a,b,c in triangles:
            for u,v,w in [(a,b,c),(b,c,a),(c,a,b)]:
                key=tuple(sorted((u,v)));edges.setdefault(key,[]).append(w);neighbors[u].add(v);neighbors[v].add(u)
        for (a,b),opposites in edges.items():
            if len(opposites)==1:boundaries[a].add(b);boundaries[b].add(a)
            elif len(opposites)!=2:raise ValueError('Nonmanifold head edge')
        points=[]
        for i,p in enumerate(old):
            if i in protected or not neighbors[i]:point=p
            elif len(boundaries[i])==2:point=.75*p+.125*old[list(boundaries[i])].sum(axis=0)
            else:
                count=len(neighbors[i]);beta=3/16 if count==3 else 3/(8*count)
                point=(1-count*beta)*p+beta*old[list(neighbors[i])].sum(axis=0)
            points.append(point.tolist())
        edge_index={}
        for edge,opposites in edges.items():
            a,b=edge;point=(old[a]+old[b])*.5 if len(opposites)==1 else (old[a]+old[b])*.375+old[opposites].sum(axis=0)*.125
            edge_index[edge]=len(points);points.append(point.tolist())
        refined=[]
        for a,b,c in triangles:
            ab=edge_index[tuple(sorted((a,b)))];bc=edge_index[tuple(sorted((b,c)))];ca=edge_index[tuple(sorted((c,a)))];refined.extend([[a,ab,ca],[ab,b,bc],[ca,bc,c],[ab,bc,ca]])
        triangles=refined
    result=component(points,triangles)
    result['landmark_indices']=landmark_indices
    return result


def main():
    landmarks=json.loads((BUILD/'face-landmarks.json').read_text())
    if len(landmarks)<468:raise ValueError('A fitted face needs all 468 topology points')
    template=[];triangles=[]
    for line in (BUILD/'canonical_face_model.obj').read_text().splitlines():
        if line.startswith('v '):template.append([float(x) for x in line.split()[1:4]])
        elif line.startswith('f '):triangles.append([int(s.split('/')[0])-1 for s in line.split()[1:]])
    canonical=np.array(template);points=[];uv=[]
    for p in landmarks[:468]:
        px=240+p['x']*200;py=285+p['y']*210
        points.append([(px-344.5)/352.56+.014,(838-py)/352.56-1.075,0.])
        uv.append([p['x'],1-p['y']])
    points=np.array(points)
    depth_scale=.70*abs(points[263,0]-points[33,0])/abs(canonical[263,0]-canonical[33,0])
    # Match cheek placement while retaining canonical nose/alar/lip depth.
    offset=.105-float(canonical[[50,280],2].mean())*depth_scale
    points[:,2]=canonical[:,2]*depth_scale+offset
    multiview=json.loads((BUILD/'multi-view-depth.json').read_text())
    if multiview['fit_p95_px']>4:raise ValueError('Multi-view fit residual is too large')
    prior=points[:,2].copy();data=np.array(multiview['z'])
    adjacency=[set() for i in range(468)]
    for tri in triangles:
        for i in tri:adjacency[i].update(j for j in tri if i!=j)
    laplacian=np.eye(468)
    for i,neighbors in enumerate(adjacency):laplacian[i,list(neighbors)]=-1/len(neighbors)
    regularizer=laplacian.T@laplacian
    points[:,2]=np.linalg.solve(np.eye(468)+.2*regularizer,.85*data+.15*prior+.2*regularizer@prior)
    # Soft feminine brow and smooth youthful cheek contours without harsh planes.
    for sign in [-1,1]:
        x=points[:,0]-(.014+sign*.08);y=points[:,1]-.283
        points[:,2]+=.0035*np.exp(-(x/.075)**2-(y/.028)**2)
    features=json.loads((ROOT/'experiments/simulator_comparison/facial_feature_observations.json').read_text())
    # Local contour warp, including surrounding skin, rather than a generic pout.
    pixel_points=np.array([[to_uv(p)[0]*200,(1-to_uv(p)[1])*210] for p in points])
    control_indices=LIP_OUTER+LIP_INNER;original=pixel_points[control_indices].copy();target=original.copy()
    target[:20,1]=features['lip_outer_y']
    target[11:20,1]=features['lip_lower_y']
    left,right=target[0].copy(),target[10].copy()
    inner_min,inner_max=target[20:,0].min(),target[20:,0].max()
    for i in range(20):
        # The actual corners have different heights. A symmetric 3.1px arc
        # previously put the left seam outside the outer lip, folding four
        # corner triangles. Keep the seam within each measured corner.
        x=left[0]+.5+(target[20+i,0]-inner_min)/(inner_max-inner_min)*(right[0]-left[0]-1)
        side=left if x<106.5 else right
        extent=abs(side[0]+(.5 if x<106.5 else -.5)-106.5)
        y=features['mouth_seam_center_y']+(side[1]-features['mouth_seam_center_y'])*abs((x-106.5)/extent)**1.6
        target[20+i]=[x,y+(-.05 if i<=10 else .05)]
    target[20]=target[0];target[30]=target[10]
    refinement=features['user_shape_refinement']
    mouth_center=np.array(refinement['mouth_center_crop_pixels'])
    target=mouth_center+(target-mouth_center)*[refinement['mouth_width_scale'],refinement['mouth_height_scale']]
    more_indices=sum(EYES,[])+features['nose_control_ids']
    original=np.vstack([original,pixel_points[more_indices]])
    target=np.vstack([target,np.array(features['eye_contours']).reshape(-1,2),features['nose_controls']])
    control_indices+=more_indices
    distance=((pixel_points[:,None]-original[None,:])**2).sum(axis=2)
    weights=np.exp(-distance/(2*4**2));delta=weights@(target-original)/np.maximum(1,weights.sum(axis=1))[:,None]
    pixel_points+=delta;pixel_points[control_indices]=target
    points[:,0]=(pixel_points[:,0]+240-344.5)/352.56+.014
    points[:,1]=(838-(pixel_points[:,1]+285))/352.56-1.075
    # User identified the nose as flattened. Lift the dorsal surface and tip
    # continuously, tapering before the philtrum and inner eye corners.
    points[:,2]+=refinement['nose_bridge_depth_raise']*np.exp(-((pixel_points[:,0]-106)/6.5)**2-((pixel_points[:,1]-102)/15)**4)
    points[:,2]+=refinement['nose_columella_depth_raise']*np.exp(-((pixel_points[:,0]-106.3)/4)**2-((pixel_points[:,1]-121.5)/4)**2)
    # Round the basal surface forward across both nostril rims. The earlier
    # steep downward plane produced a broad black underside in all five views.
    points[:,2]+=refinement['nasal_base_support']*np.exp(-((pixel_points[:,0]-106.3)/10.5)**2-((pixel_points[:,1]-119.5)/4.5)**2)
    # Soft rounded apple-cheek fullness without sharp fourth-power creases.
    for cx,cy in [(72,114),(138,115)]:
        points[:,2]+=.0055*np.exp(-((pixel_points[:,0]-cx)/22)**2-((pixel_points[:,1]-cy)/14)**2)
    # The recorded alae taper into the cheeks. Narrow the surrounding patch,
    # not just two isolated control vertices, which left a wide nasal pedestal.
    nasal_weight=np.exp(-((pixel_points[:,1]-118)/7)**4)
    nasal_weight*=np.exp(-((pixel_points[:,0]-106.3)/18)**4)
    points[:,0]-=(pixel_points[:,0]-106.3)/352.56*.10*nasal_weight
    # Put paired upper/lower lip seam points on the same depth curve. Small
    # inherited depth mismatches were making the closed mouth look open in 3D.
    for a,b in zip(LIP_INNER[:11],[LIP_INNER[0]]+list(reversed(LIP_INNER[10:]))):
        depth=(points[a,2]+points[b,2])*.5
        points[a,2]=points[b,2]=depth
    for i in [0,10]:points[LIP_INNER[i]]=points[LIP_OUTER[i]]
    polygons=[[uv[i] for i in loop] for loop in EYES+[LIP_OUTER]]
    face_triangles=[tri for tri in triangles if not any(inside(np.mean(np.array(uv)[tri],axis=0),polygon) for polygon in polygons)]
    front=component(points,face_triangles,uv)
    # Sculpt the upper/lower vermilion independently. The previous shallow
    # two-strip ribbon receded toward its seam and looked like a flat cutout.
    lip_points=[];lip_uv=[];lip_tri=[];profile=features['lip_profile']
    lip_levels=np.linspace(0,1,profile['cross_sections'])
    for row,t in enumerate(lip_levels):
        for i,(a,b) in enumerate(zip(LIP_OUTER,LIP_INNER)):
            point=points[a]*(1-t)+points[b]*t
            bulge=profile['upper_bulge'] if i<=10 else profile['lower_bulge']
            point[2]+=(bulge*math.sin(math.pi*t)+.001*t)*abs(math.sin(math.pi*i/10))
            lip_points.append(point);lip_uv.append(np.array(uv[a])*(1-t)+np.array(uv[b])*t)
        if row:
            for i in range(20):
                a=(row-1)*20+i;b=(row-1)*20+(i+1)%20;c=row*20+i;d=row*20+(i+1)%20;lip_tri.extend([[a,b,c],[b,d,c]])
    bridge_points=[points[i].copy() for i in OVAL];bridge_tri=[]
    center=np.array([.014,.2,-.045]);boundary=np.array(bridge_points)
    observed=json.loads((ROOT/'experiments/simulator_comparison/robot_shape_observations.json').read_text())
    outline=np.array([[(240+x-344.5)/352.56+.014,(838-(285+y))/352.56-1.075] for x,y in observed['head_outline_crop_pixels']])
    equator=[]
    for p in boundary:
        direction=p[:2]-center[:2];hits=[]
        for a,b in zip(outline,np.roll(outline,-1,axis=0)):
            matrix=np.column_stack([direction,a-b])
            if abs(np.linalg.det(matrix))<1e-10:continue
            t,u=np.linalg.solve(matrix,a-center[:2])
            if t>0 and 0<=u<=1:hits.append(t)
        if not hits:raise ValueError('Head outline does not enclose the fitted face')
        xy=center[:2]+direction*max(hits)
        equator.append([*xy,min(-.055,float(p[2]-.02))])
    equator=np.array(equator)
    # Match the facial surface tangent at the seam instead of adding a helmet.
    tangents=[]
    for index,p,q in zip(OVAL,boundary,equator):
        neighbors={i for tri in face_triangles if index in tri for i in tri if i not in OVAL}
        tangent=p-points[list(neighbors)].mean(axis=0) if neighbors else q-p
        tangent=tangent/max(np.linalg.norm(tangent),1e-8)*np.linalg.norm(q-p)
        # Small jaw margins must not inherit a full head-depth-sized tangent.
        # That previously pushed the chin below the recorded silhouette.
        limit=1.5*np.linalg.norm((q-p)[:2]);length=np.linalg.norm(tangent[:2])
        if length>limit:tangent[:2]*=limit/length
        tangents.append(tangent)
    tangents=np.array(tangents);end_tangents=np.zeros_like(equator);end_tangents[:,2]=-np.linalg.norm(equator-boundary,axis=1)
    count=len(OVAL)
    for row,t in enumerate(np.linspace(0,1,13)[1:],start=1):
        ring=(2*t**3-3*t**2+1)*boundary+(t**3-2*t**2+t)*tangents+(-2*t**3+3*t**2)*equator+(t**3-t**2)*end_tangents
        bridge_points.extend(ring.tolist())
        for i in range(count):
            a=(row-1)*count+i;b=(row-1)*count+(i+1)%count;c=row*count+i;d=row*count+(i+1)%count;bridge_tri.extend([[a,c,b],[b,c,d]])
    back_points=equator.tolist();back_tri=[]
    skull_center=np.array([0.,.215,-.042])
    for row,theta in enumerate(np.linspace(0,math.pi/2,10)[1:-1],start=1):
        ring=(equator-skull_center)*math.cos(theta)+skull_center
        dy=np.clip((ring[:,1]-skull_center[1])/.215,-1.,1.)
        nape_u=np.clip(-dy,0.,1.)
        ring[:,0]*=(1.-.42*(nape_u**1.75)*math.sin(theta))
        ring[:,1]+=0.025*nape_u*math.sin(theta)
        ring[:,2]=equator[:,2]*math.cos(theta)+skull_center[2]*(1-math.cos(theta))-.162*(1.-.54*(nape_u**1.55))*math.sin(theta)
        back_points.extend(ring.tolist())
        for i in range(count):
            a=(row-1)*count+i;b=(row-1)*count+(i+1)%count;c=row*count+i;d=row*count+(i+1)%count;back_tri.extend([[a,c,b],[b,c,d]])
    tip=len(back_points);back_points.append([0.,.215,-.204])
    for i in range(count):back_tri.append([tip-count+i,tip,tip-count+(i+1)%count])
    # Consistent outward winding is necessary for smooth seam normals.
    lip_tri=[tri[::-1] for tri in lip_tri if np.linalg.norm(np.cross(lip_points[tri[1]]-lip_points[tri[0]],lip_points[tri[2]]-lip_points[tri[0]]))>1e-14]
    bridge_tri=[tri[::-1] for tri in bridge_tri];back_tri=[tri[::-1] for tri in back_tri]
    scalp_front=component(bridge_points,bridge_tri);scalp_back=component(back_points,back_tri)
    head=refine_nasal_patch(smooth_head([front,scalp_front,scalp_back]))
    # Sculpt the tip on the subdivided surface rather than pinning one vertex
    # into a spike. Keep the tip anterior to the lifted dorsal bridge.
    surface=np.array(head['points'])
    surface_pixels=np.array([[to_uv(p)[0]*200,(1-to_uv(p)[1])*210] for p in surface])
    tip_weight=np.exp(-((surface_pixels[:,0]-106.5)/5)**2-((surface_pixels[:,1]-111.5)/3)**2)
    surface[:,2]+=refinement['nose_tip_surface_raise']*tip_weight*(surface[:,2]>.12)
    head['points']=surface.round(7).tolist()
    nostrils=carve_nostrils(head,features)
    lips=component(lip_points,lip_tri,lip_uv)
    lips.update(colors=[],rows=len(lip_levels),columns=20,inner_offset=(len(lip_levels)-1)*20)
    for t in lip_levels:
        for i in range(20):
            skin_color=np.array([209,165,147],dtype=float);pigment=np.array(profile['upper_rgb'] if i<=10 else profile['lower_rgb'],dtype=float)
            pigment_weight=min(1,t/.35) if i<=10 else t**.4
            color=skin_color+(pigment-skin_color)*pigment_weight
            color+=(np.array(profile['seam_rgb'])-color)*max(0,(t-.65)/.35)
            lips['colors'].append(srgb_color(color))
    eyes=[]
    for loop,iris in zip(EYES,[468,473]):
        pts=points[loop];center=pts.mean(axis=0);width=float(pts[:,0].max()-pts[:,0].min())
        ip=landmarks[iris]
        iris_points=np.array([[landmarks[i]['x']*200,landmarks[i]['y']*210] for i in range(iris+1,iris+5)])
        horizontal=(iris_points[0]-iris_points[2])*.5
        vertical=(iris_points[1]-iris_points[3])*.5
        iris_radii=[float(np.linalg.norm(horizontal)/352.56),float(np.linalg.norm(vertical)/352.56)]
        iris_angle=float(math.atan2(-horizontal[1],horizontal[0]))
        radius=np.array([width*.55,width*.49,.032])
        # Every rim point must lie in front of the globe's front hemisphere.
        q=1-(((pts[:,:2]-center[:2])/radius[:2])**2).sum(axis=1)
        front_surface_depth=radius[2]*np.sqrt(np.maximum(.001,q))
        center[2]=float(np.min(pts[:,2]-front_surface_depth)-.002)
        eyes.append({'center':center.tolist(),'radius':radius.tolist(),
          'iris':[(240+ip['x']*200-344.5)/352.56+.014,(838-(285+ip['y']*210))/352.56-1.075,float(center[2]+.022)],
          'iris_radius':iris_radii[0],'iris_radii':iris_radii,'iris_angle':iris_angle,
          'iris_basis':'Four cached iris-boundary landmarks in the original frontal crop; projected ellipse, not anatomical measurements',
          'lid':(points[loop]+[0,0,.001]).tolist()})
    image=Image.open(BUILD/'face.jpg').convert('RGB');skin=np.median(np.array(image)[28:45,70:125].reshape(-1,3),axis=0).astype(int).tolist()
    result={'schema':'vf-fitted-face-1','source':'User recording 730a70b7; local MediaPipe landmark fit; Apache-2.0 canonical facial topology',
      'depth_basis':multiview['depth_basis']+'; regularized by canonical facial topology',
      'feature_basis':features['eye_contour_method'],
      'preview_lighting':features.get('preview_lighting'),
      'multiview_fit':{key:multiview[key] for key in ['fit_median_px','fit_p95_px','views']},
      'head':head,'face':component(points,face_triangles,uv),'lips':lips,'nostrils':nostrils,
      'ears':[sculpt_ear(-1),sculpt_ear(1)],'ear_basis':'Recorded front and oblique outline; inferred volumetric helix, antihelix, concha and tragus; not a scan',
      'scalp_front':scalp_front,
      'scalp_back':scalp_back,'eyes':eyes,'brows':[((points[upper]+points[lower])*.5).tolist() for upper,lower in zip(BROWS,BROW_LOWER)],
      'mouth_inner':points[LIP_INNER].tolist(),'skin_rgb':skin,
      'outline_basis':observed['reference'],'outline_uncertainty':observed['uncertainty'],
      'nose_depth_over_cheek':float(surface[head['landmark_indices'][1],2]-surface[[head['landmark_indices'][i] for i in [50,280]],2].mean()),
      'nose_tip':head['points'][head['landmark_indices'][1]]}
    (OUT/'robot-face-geometry.json').write_text(json.dumps(result,separators=(',',':')),encoding='utf-8')
    image.save(OUT/'robot-face-fit.jpg',quality=98)
    (OUT/'vendor/MEDIAPIPE-LICENSE.txt').write_bytes((BUILD/'MEDIAPIPE-LICENSE.txt').read_bytes())
    print(json.dumps({'face_vertices':len(points),'nose_depth_over_cheek':result['nose_depth_over_cheek'],'eye_sockets':len(eyes),'front_triangles':len(face_triangles)}))


if __name__=='__main__':main()
