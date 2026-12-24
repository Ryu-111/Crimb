import{M as e,N as t,P as n,R as r,V as i,a,c as o,d as s,i as c,j as l,l as u,o as d,s as f,u as p}from"./index-KZt6RTg9.js";import{A as m,B as h,C as g,E as _,I as ee,L as v,M as y,R as b,S as x,T as te,V as S,_ as C,c as ne,f as re,h as w,i as T,j as E,k as ie,l as ae,m as D,n as O,o as oe,p as k,r as se,t as A,u as j,x as M,z as N}from"./three.module-Cat0mqW4.js";var P=i(r(),1),F=new T,I=new N,ce=class extends k{constructor(){super(),this.isLineSegmentsGeometry=!0,this.type=`LineSegmentsGeometry`,this.setIndex([0,2,1,2,3,1,2,4,3,4,5,3,4,6,5,6,7,5]),this.setAttribute(`position`,new j([-1,2,0,1,2,0,-1,1,0,1,1,0,-1,0,0,1,0,0,-1,-1,0,1,-1,0],3)),this.setAttribute(`uv`,new j([-1,2,1,2,-1,1,1,1,-1,-1,1,-1,-1,-2,1,-2],2))}applyMatrix4(e){let t=this.attributes.instanceStart,n=this.attributes.instanceEnd;return t!==void 0&&(t.applyMatrix4(e),n.applyMatrix4(e),t.needsUpdate=!0),this.boundingBox!==null&&this.computeBoundingBox(),this.boundingSphere!==null&&this.computeBoundingSphere(),this}setPositions(e){let t;e instanceof Float32Array?t=e:Array.isArray(e)&&(t=new Float32Array(e));let n=new D(t,6,1);return this.setAttribute(`instanceStart`,new w(n,3,0)),this.setAttribute(`instanceEnd`,new w(n,3,3)),this.instanceCount=this.attributes.instanceStart.count,this.computeBoundingBox(),this.computeBoundingSphere(),this}setColors(e){let t;e instanceof Float32Array?t=e:Array.isArray(e)&&(t=new Float32Array(e));let n=new D(t,6,1);return this.setAttribute(`instanceColorStart`,new w(n,3,0)),this.setAttribute(`instanceColorEnd`,new w(n,3,3)),this}fromWireframeGeometry(e){return this.setPositions(e.attributes.position.array),this}fromEdgesGeometry(e){return this.setPositions(e.attributes.position.array),this}fromMesh(e){return this.fromWireframeGeometry(new S(e.geometry)),this}fromLineSegments(e){let t=e.geometry;return this.setPositions(t.attributes.position.array),this}computeBoundingBox(){this.boundingBox===null&&(this.boundingBox=new T);let e=this.attributes.instanceStart,t=this.attributes.instanceEnd;e!==void 0&&t!==void 0&&(this.boundingBox.setFromBufferAttribute(e),F.setFromBufferAttribute(t),this.boundingBox.union(F))}computeBoundingSphere(){this.boundingSphere===null&&(this.boundingSphere=new y),this.boundingBox===null&&this.computeBoundingBox();let e=this.attributes.instanceStart,t=this.attributes.instanceEnd;if(e!==void 0&&t!==void 0){let n=this.boundingSphere.center;this.boundingBox.getCenter(n);let r=0;for(let i=0,a=e.count;i<a;i++)I.fromBufferAttribute(e,i),r=Math.max(r,n.distanceToSquared(I)),I.fromBufferAttribute(t,i),r=Math.max(r,n.distanceToSquared(I));this.boundingSphere.radius=Math.sqrt(r),isNaN(this.boundingSphere.radius)&&console.error(`THREE.LineSegmentsGeometry.computeBoundingSphere(): Computed radius is NaN. The instanced position data is likely to have NaN values.`,this)}}toJSON(){}};O.line={worldUnits:{value:1},linewidth:{value:1},resolution:{value:new b},dashOffset:{value:0},dashScale:{value:1},dashSize:{value:1},gapSize:{value:1}},A.line={uniforms:v.merge([O.common,O.fog,O.line]),vertexShader:`
		#include <common>
		#include <color_pars_vertex>
		#include <fog_pars_vertex>
		#include <logdepthbuf_pars_vertex>
		#include <clipping_planes_pars_vertex>

		uniform float linewidth;
		uniform vec2 resolution;

		attribute vec3 instanceStart;
		attribute vec3 instanceEnd;

		attribute vec3 instanceColorStart;
		attribute vec3 instanceColorEnd;

		#ifdef WORLD_UNITS

			varying vec4 worldPos;
			varying vec3 worldStart;
			varying vec3 worldEnd;

			#ifdef USE_DASH

				varying vec2 vUv;

			#endif

		#else

			varying vec2 vUv;

		#endif

		#ifdef USE_DASH

			uniform float dashScale;
			attribute float instanceDistanceStart;
			attribute float instanceDistanceEnd;
			varying float vLineDistance;

		#endif

		float trimSegmentAlpha( const in vec4 start, const in vec4 end ) {

			// compute the interpolation factor needed to trim the segment so it terminates
			// between the camera plane and the near plane

			// conservative estimate of the near plane
			float a = projectionMatrix[ 2 ][ 2 ]; // 3nd entry in 3th column
			float b = projectionMatrix[ 3 ][ 2 ]; // 3nd entry in 4th column

			// we need different nearEstimate formula for reversed and default depth buffer
			// a is positive with a reversed depth buffer so it can be used for controlling the code flow
			float nearEstimate = ( a > 0.0 ) ? ( - b / ( a + 1.0 ) ) : ( - 0.5 * b / a );

			return ( nearEstimate - start.z ) / ( end.z - start.z );

		}

		void main() {

			#ifdef USE_COLOR

				vColor.xyz = ( position.y < 0.5 ) ? instanceColorStart : instanceColorEnd;

			#endif

			float aspect = resolution.x / resolution.y;

			// camera space
			vec4 start = modelViewMatrix * vec4( instanceStart, 1.0 );
			vec4 end = modelViewMatrix * vec4( instanceEnd, 1.0 );

			#ifdef USE_DASH

				float lineDistanceStart = dashScale * instanceDistanceStart;
				float lineDistanceEnd = dashScale * instanceDistanceEnd;

			#endif

			#ifdef WORLD_UNITS

				worldStart = start.xyz;
				worldEnd = end.xyz;

			#else

				vUv = uv;

			#endif

			// special case for perspective projection, and segments that terminate either in, or behind, the camera plane
			// clearly the gpu firmware has a way of addressing this issue when projecting into ndc space
			// but we need to perform ndc-space calculations in the shader, so we must address this issue directly
			// perhaps there is a more elegant solution -- WestLangley

			bool perspective = ( projectionMatrix[ 2 ][ 3 ] == - 1.0 ); // 4th entry in the 3rd column

			if ( perspective ) {

				if ( start.z < 0.0 && end.z >= 0.0 ) {

					float alpha = trimSegmentAlpha( start, end );
					end.xyz = mix( start.xyz, end.xyz, alpha );

					#ifdef USE_DASH

						lineDistanceEnd = mix( lineDistanceStart, lineDistanceEnd, alpha );

					#endif

				} else if ( end.z < 0.0 && start.z >= 0.0 ) {

					float alpha = trimSegmentAlpha( end, start );
					start.xyz = mix( end.xyz, start.xyz, alpha );

					#ifdef USE_DASH

						lineDistanceStart = mix( lineDistanceEnd, lineDistanceStart, alpha );

					#endif

				}

			}

			#ifdef USE_DASH

				vLineDistance = ( position.y < 0.5 ) ? lineDistanceStart : lineDistanceEnd;
				vUv = uv;

			#endif

			// clip space
			vec4 clipStart = projectionMatrix * start;
			vec4 clipEnd = projectionMatrix * end;

			// ndc space
			vec3 ndcStart = clipStart.xyz / clipStart.w;
			vec3 ndcEnd = clipEnd.xyz / clipEnd.w;

			// direction
			vec2 dir = ndcEnd.xy - ndcStart.xy;

			// account for clip-space aspect ratio
			dir.x *= aspect;
			dir = normalize( dir );

			#ifdef WORLD_UNITS

				vec3 worldDir = normalize( end.xyz - start.xyz );
				vec3 tmpFwd = perspective ? normalize( mix( start.xyz, end.xyz, 0.5 ) ) : vec3( 0.0, 0.0, - 1.0 );
				vec3 worldUp = normalize( cross( worldDir, tmpFwd ) );
				vec3 worldFwd = cross( worldDir, worldUp );
				worldPos = position.y < 0.5 ? start: end;

				// height offset
				float hw = linewidth * 0.5;
				worldPos.xyz += position.x < 0.0 ? hw * worldUp : - hw * worldUp;

				// don't extend the line if we're rendering dashes because we
				// won't be rendering the endcaps
				#ifndef USE_DASH

					// cap extension
					worldPos.xyz += position.y < 0.5 ? - hw * worldDir : hw * worldDir;

					// add width to the box
					worldPos.xyz += worldFwd * hw;

					// endcaps
					if ( position.y > 1.0 || position.y < 0.0 ) {

						worldPos.xyz -= worldFwd * 2.0 * hw;

					}

				#endif

				// project the worldpos
				vec4 clip = projectionMatrix * worldPos;

				// shift the depth of the projected points so the line
				// segments overlap neatly
				vec3 clipPose = ( position.y < 0.5 ) ? ndcStart : ndcEnd;

				// only shift the depth of vertices in front of the camera (#35137)
				if ( clip.w > 0.0 ) clip.z = clipPose.z * clip.w;

			#else

				vec2 offset = vec2( dir.y, - dir.x );
				// undo aspect ratio adjustment
				dir.x /= aspect;
				offset.x /= aspect;

				// sign flip
				if ( position.x < 0.0 ) offset *= - 1.0;

				// endcaps
				if ( position.y < 0.0 ) {

					offset += - dir;

				} else if ( position.y > 1.0 ) {

					offset += dir;

				}

				// adjust for linewidth
				offset *= linewidth;

				// adjust for clip-space to screen-space conversion // maybe resolution should be based on viewport ...
				offset /= resolution.y;

				// select end
				vec4 clip = ( position.y < 0.5 ) ? clipStart : clipEnd;

				// back to clip space
				offset *= clip.w;

				clip.xy += offset;

			#endif

			gl_Position = clip;

			vec4 mvPosition = ( position.y < 0.5 ) ? start : end; // this is an approximation

			#include <logdepthbuf_vertex>
			#include <clipping_planes_vertex>
			#include <fog_vertex>

		}
		`,fragmentShader:`
		uniform vec3 diffuse;
		uniform float opacity;
		uniform float linewidth;

		#ifdef USE_DASH

			uniform float dashOffset;
			uniform float dashSize;
			uniform float gapSize;

		#endif

		varying float vLineDistance;

		#ifdef WORLD_UNITS

			varying vec4 worldPos;
			varying vec3 worldStart;
			varying vec3 worldEnd;

			#ifdef USE_DASH

				varying vec2 vUv;

			#endif

		#else

			varying vec2 vUv;

		#endif

		#include <common>
		#include <color_pars_fragment>
		#include <fog_pars_fragment>
		#include <logdepthbuf_pars_fragment>
		#include <clipping_planes_pars_fragment>

		vec2 closestLineToLine(vec3 p1, vec3 p2, vec3 p3, vec3 p4) {

			float mua;
			float mub;

			vec3 p13 = p1 - p3;
			vec3 p43 = p4 - p3;

			vec3 p21 = p2 - p1;

			float d1343 = dot( p13, p43 );
			float d4321 = dot( p43, p21 );
			float d1321 = dot( p13, p21 );
			float d4343 = dot( p43, p43 );
			float d2121 = dot( p21, p21 );

			float denom = d2121 * d4343 - d4321 * d4321;

			float numer = d1343 * d4321 - d1321 * d4343;

			mua = numer / denom;
			mua = clamp( mua, 0.0, 1.0 );
			mub = ( d1343 + d4321 * ( mua ) ) / d4343;
			mub = clamp( mub, 0.0, 1.0 );

			return vec2( mua, mub );

		}

		void main() {

			float alpha = opacity;
			vec4 diffuseColor = vec4( diffuse, alpha );

			#include <clipping_planes_fragment>

			#ifdef USE_DASH

				if ( vUv.y < - 1.0 || vUv.y > 1.0 ) discard; // discard endcaps

				if ( mod( vLineDistance + dashOffset, dashSize + gapSize ) > dashSize ) discard; // todo - FIX

			#endif

			#ifdef WORLD_UNITS

				float len;

				if ( isOrthographic ) {

					// View rays are parallel to the z axis so the distance reduces to camera-space XY
					vec2 lineDir = worldEnd.xy - worldStart.xy;
					float t = clamp( dot( worldPos.xy - worldStart.xy, lineDir ) / dot( lineDir, lineDir ), 0.0, 1.0 );
					len = length( worldStart.xy + lineDir * t - worldPos.xy );

				} else {

					// Find the closest points on the view ray and the line segment
					vec3 rayEnd = normalize( worldPos.xyz ) * 1e5;
					vec3 lineDir = worldEnd - worldStart;
					vec2 params = closestLineToLine( worldStart, worldEnd, vec3( 0.0, 0.0, 0.0 ), rayEnd );

					vec3 p1 = worldStart + lineDir * params.x;
					vec3 p2 = rayEnd * params.y;
					vec3 delta = p1 - p2;
					len = length( delta );

				}

				float norm = len / linewidth;

				#ifndef USE_DASH

					#ifdef USE_ALPHA_TO_COVERAGE

						float dnorm = fwidth( norm );
						alpha = 1.0 - smoothstep( 0.5 - dnorm, 0.5 + dnorm, norm );

					#else

						if ( norm > 0.5 ) {

							discard;

						}

					#endif

				#endif

			#else

				#ifdef USE_ALPHA_TO_COVERAGE

					// artifacts appear on some hardware if a derivative is taken within a conditional
					float a = vUv.x;
					float b = ( vUv.y > 0.0 ) ? vUv.y - 1.0 : vUv.y + 1.0;
					float len2 = a * a + b * b;
					float dlen = fwidth( len2 );

					if ( abs( vUv.y ) > 1.0 ) {

						alpha = 1.0 - smoothstep( 1.0 - dlen, 1.0 + dlen, len2 );

					}

				#else

					if ( abs( vUv.y ) > 1.0 ) {

						float a = vUv.x;
						float b = ( vUv.y > 0.0 ) ? vUv.y - 1.0 : vUv.y + 1.0;
						float len2 = a * a + b * b;

						if ( len2 > 1.0 ) discard;

					}

				#endif

			#endif

			#include <logdepthbuf_fragment>
			#include <color_fragment>

			gl_FragColor = vec4( diffuseColor.rgb, alpha );

			#include <tonemapping_fragment>
			#include <colorspace_fragment>
			#include <fog_fragment>
			#include <premultiplied_alpha_fragment>

		}
		`};var le=class extends E{constructor(e){super({type:`LineMaterial`,uniforms:v.clone(A.line.uniforms),vertexShader:A.line.vertexShader,fragmentShader:A.line.fragmentShader,clipping:!0}),this.isLineMaterial=!0,this.setValues(e)}get color(){return this.uniforms.diffuse.value}set color(e){this.uniforms.diffuse.value=e}get worldUnits(){return`WORLD_UNITS`in this.defines}set worldUnits(e){e===!0!==this.worldUnits&&(this.needsUpdate=!0),e===!0?this.defines.WORLD_UNITS=``:delete this.defines.WORLD_UNITS}get linewidth(){return this.uniforms.linewidth.value}set linewidth(e){this.uniforms.linewidth&&(this.uniforms.linewidth.value=e)}get dashed(){return`USE_DASH`in this.defines}set dashed(e){e===!0!==this.dashed&&(this.needsUpdate=!0),e===!0?this.defines.USE_DASH=``:delete this.defines.USE_DASH}get dashScale(){return this.uniforms.dashScale.value}set dashScale(e){this.uniforms.dashScale.value=e}get dashSize(){return this.uniforms.dashSize.value}set dashSize(e){this.uniforms.dashSize.value=e}get dashOffset(){return this.uniforms.dashOffset.value}set dashOffset(e){this.uniforms.dashOffset.value=e}get gapSize(){return this.uniforms.gapSize.value}set gapSize(e){this.uniforms.gapSize.value=e}get opacity(){return this.uniforms.opacity.value}set opacity(e){this.uniforms&&(this.uniforms.opacity.value=e)}get resolution(){return this.uniforms.resolution.value}set resolution(e){this.uniforms.resolution.value.copy(e)}get alphaToCoverage(){return`USE_ALPHA_TO_COVERAGE`in this.defines}set alphaToCoverage(e){this.defines&&(e===!0!==this.alphaToCoverage&&(this.needsUpdate=!0),e===!0?this.defines.USE_ALPHA_TO_COVERAGE=``:delete this.defines.USE_ALPHA_TO_COVERAGE)}},L=new h,R=new N,z=new N,B=new h,V=new h,H=new h,U=new N,W=new x,G=new C,K=new N,q=new T,J=new y,Y=new h,X,Z;function Q(e,t,n){return Y.set(0,0,-t,1).applyMatrix4(e.projectionMatrix),Y.multiplyScalar(1/Y.w),Y.x=Z/n.width,Y.y=Z/n.height,Y.applyMatrix4(e.projectionMatrixInverse),Y.multiplyScalar(1/Y.w),Math.abs(Math.max(Y.x,Y.y))}function ue(e,t){let n=e.matrixWorld,r=e.geometry,i=r.attributes.instanceStart,a=r.attributes.instanceEnd,o=Math.min(r.instanceCount,i.count);for(let r=0,s=o;r<s;r++){G.start.fromBufferAttribute(i,r),G.end.fromBufferAttribute(a,r),G.applyMatrix4(n);let o=new N,s=new N;X.distanceSqToSegment(G.start,G.end,s,o),s.distanceTo(o)<Z*.5&&t.push({point:s,pointOnLine:o,distance:X.origin.distanceTo(s),object:e,face:null,faceIndex:r,uv:null,uv1:null})}}function de(e,t,n){let r=t.projectionMatrix,i=e.material.resolution,a=e.matrixWorld,o=e.geometry,s=o.attributes.instanceStart,c=o.attributes.instanceEnd,l=Math.min(o.instanceCount,s.count),u=-t.near;X.at(1,H),H.w=1,H.applyMatrix4(t.matrixWorldInverse),H.applyMatrix4(r),H.multiplyScalar(1/H.w),H.x*=i.x/2,H.y*=i.y/2,H.z=0,U.copy(H),W.multiplyMatrices(t.matrixWorldInverse,a);for(let t=0,o=l;t<o;t++){if(B.fromBufferAttribute(s,t),V.fromBufferAttribute(c,t),B.w=1,V.w=1,B.applyMatrix4(W),V.applyMatrix4(W),B.z>u&&V.z>u)continue;if(B.z>u){let e=B.z-V.z,t=(B.z-u)/e;B.lerp(V,t)}else if(V.z>u){let e=V.z-B.z,t=(V.z-u)/e;V.lerp(B,t)}B.applyMatrix4(r),V.applyMatrix4(r),B.multiplyScalar(1/B.w),V.multiplyScalar(1/V.w),B.x*=i.x/2,B.y*=i.y/2,V.x*=i.x/2,V.y*=i.y/2,G.start.copy(B),G.start.z=0,G.end.copy(V),G.end.z=0;let o=G.closestPointToPointParameter(U,!0);G.at(o,K);let l=M.lerp(B.z,V.z,o),d=l>=-1&&l<=1,f=U.distanceTo(K)<Z*.5;if(d&&f){G.start.fromBufferAttribute(s,t),G.end.fromBufferAttribute(c,t),G.start.applyMatrix4(a),G.end.applyMatrix4(a);let r=new N,i=new N;X.distanceSqToSegment(G.start,G.end,i,r),n.push({point:i,pointOnLine:r,distance:X.origin.distanceTo(i),object:e,face:null,faceIndex:t,uv:null,uv1:null})}}}var fe=class extends g{constructor(e=new ce,t=new le({color:Math.random()*0xffffff})){super(e,t),this.isLineSegments2=!0,this.type=`LineSegments2`}computeLineDistances(){let e=this.geometry,t=e.attributes.instanceStart,n=e.attributes.instanceEnd,r=new Float32Array(2*t.count);for(let e=0,i=0,a=t.count;e<a;e++,i+=2)R.fromBufferAttribute(t,e),z.fromBufferAttribute(n,e),r[i]=i===0?0:r[i-1],r[i+1]=r[i]+R.distanceTo(z);let i=new D(r,2,1);return e.setAttribute(`instanceDistanceStart`,new w(i,1,0)),e.setAttribute(`instanceDistanceEnd`,new w(i,1,1)),this}raycast(e,t){let n=this.material.worldUnits,r=e.camera;if(r===null&&!n&&console.error(`LineSegments2: "Raycaster.camera" needs to be set in order to raycast against LineSegments2 while worldUnits is set to false.`),n===!1&&(this.material.resolution.x===0||this.material.resolution.y===0))return;let i=e.params.Line2===void 0?0:e.params.Line2.threshold||0;X=e.ray;let a=this.matrixWorld,o=this.geometry,s=this.material;Z=s.linewidth+i,o.boundingSphere===null&&o.computeBoundingSphere(),J.copy(o.boundingSphere).applyMatrix4(a);let c;if(c=n?Z*.5:Q(r,Math.max(r.near,J.distanceToPoint(X.origin)),s.resolution),J.radius+=c,X.intersectsSphere(J)===!1)return;o.boundingBox===null&&o.computeBoundingBox(),q.copy(o.boundingBox).applyMatrix4(a);let l;l=n?Z*.5:Q(r,Math.max(r.near,q.distanceToPoint(X.origin)),s.resolution),q.expandByScalar(l),X.intersectsBox(q)!==!1&&(n?ue(this,t):de(this,r,t))}onBeforeRender(e){let t=this.material.uniforms;t&&t.resolution&&(e.getViewport(L),this.material.uniforms.resolution.value.set(L.z,L.w))}};function pe(e,t){let n=[],r=[];for(let e of t?.frames??[])for(let t of e)!t||t[2]<=0||(n.push(t[0]/t[2]),r.push(t[1]/t[2]));let i=new Uint8Array(e.vertices.length);if(n.length>=32){let t=e=>{e.sort((e,t)=>e-t);let t=e[Math.floor((e.length-1)*.01)],n=e[Math.ceil((e.length-1)*.99)],r=Math.max(.08,(n-t)*.23);return[t-r,n+r]},[a,o]=t(n),[s,c]=t(r);e.vertices.forEach(([e,t,n],r)=>{n>0&&e/n>=a&&e/n<=o&&t/n>=s&&t/n<=c&&(i[r]=1)})}else i.fill(1);let a=e.triangles.map(([t,n,r])=>{let[i,a,o]=[e.vertices[t],e.vertices[n],e.vertices[r]],s=(e,t)=>Math.hypot(e[0]-t[0],e[1]-t[1],e[2]-t[2]);return Math.max(s(i,a),s(a,o),s(o,i))}),o=[...a].sort((e,t)=>e-t),s=o[Math.floor(o.length/2)]*5;if(!(s>0))return e;let c=e.triangles.filter((e,t)=>a[t]<=s&&e.every(e=>i[e])),l=c.length>=Math.max(1,e.triangles.length*.1)?c:e.triangles.filter((e,t)=>a[t]<=s),u=Int32Array.from(e.vertices,(e,t)=>t),d=e=>{for(;u[e]!==e;)u[e]=u[u[e]],e=u[e];return e};for(let[e,t,n]of l){let r=d(e);u[d(t)]=r,u[d(n)]=r}let f=new Map;for(let[e]of l){let t=d(e);f.set(t,(f.get(t)??0)+1)}let p=[...f.values()].reduce((e,t)=>Math.max(e,t),0),m=[],h=[],g=new Map,_=l.filter(([e])=>f.get(d(e))>=p*.07).map(t=>t.map(t=>{let n=g.get(t);return n===void 0?(g.set(t,m.length),m.push(e.vertices[t]),e.uv&&h.push(e.uv[t]),m.length-1):n}));return _.length?e.uv?{vertices:m,triangles:_,uv:h,texture:e.texture}:{vertices:m,triangles:_}:e}var $=l();a.register(f,d,o,u);function me({distances:e,fps:t,currentTime:n,onSeek:r}){let i=(0,P.useRef)(null),a=(0,P.useRef)(null),o=(0,P.useMemo)(()=>({datasets:[{label:`腰と壁の距離（推定）`,data:e.map((e,n)=>({x:n/t,y:e===null?null:e*100})),borderColor:`#38bdf8`,pointRadius:1,borderWidth:2,spanGaps:!1}]}),[e,t]),s=(0,P.useMemo)(()=>({id:`video-position`,afterDraw(e){let{ctx:t,chartArea:r,scales:i}=e,a=i.x?.getPixelForValue(n?.()??0);a===void 0||a<r.left||a>r.right||(t.save(),t.strokeStyle=`#fbbf24`,t.lineWidth=2,t.beginPath(),t.moveTo(a,r.top),t.lineTo(a,r.bottom),t.stroke(),t.restore())}}),[n]);return(0,P.useEffect)(()=>{if(!n)return;let r=0,o=-1,s=()=>{let c=n();if(c!==o){o=c;let n=e[Math.round(c*t)];if(a.current){let e=n==null?`推定値なし`:`約 ${Math.round(n*100)} cm`;a.current.textContent=`${c.toFixed(1)} 秒 · ${e}`}i.current?.draw()}r=requestAnimationFrame(s)};return s(),()=>cancelAnimationFrame(r)},[n,e,t]),(0,$.jsxs)(`section`,{className:`space-y-2 rounded-xl bg-slate-800/70 p-3`,children:[(0,$.jsxs)(`div`,{className:`flex flex-wrap items-baseline justify-between gap-x-2`,children:[(0,$.jsx)(`h3`,{className:`font-semibold`,children:`腰と壁の距離（推定）`}),(0,$.jsx)(`span`,{ref:a,className:`text-sm font-semibold tabular-nums text-amber-300`})]}),(0,$.jsx)(c,{ref:i,data:o,plugins:[s],role:`img`,"aria-label":`腰と壁の推定距離の推移`,options:{animation:!1,onClick(n,i,a){let o=n.x==null?void 0:a.scales.x?.getValueForPixel(n.x);o!==void 0&&Number.isFinite(o)&&r?.(Math.min((e.length-1)/t,Math.max(0,o)))},normalized:!0,parsing:!1,scales:{x:{type:`linear`,min:0,title:{display:!0,text:`動画の時刻（秒）`,color:`#cbd5e1`},ticks:{color:`#cbd5e1`}},y:{beginAtZero:!0,title:{display:!0,text:`距離（cm）`,color:`#cbd5e1`},ticks:{color:`#cbd5e1`}}}}}),(0,$.jsx)(`p`,{className:`text-xs text-slate-400`,children:`タップした時刻に動画と3Dが移動します。黄色い線は再生位置、空白は推定値なし。`})]})}function he({contacts:r,fps:i,currentTime:a,onSeek:o}){let[s,c]=(0,P.useState)(0);(0,P.useEffect)(()=>{if(!a)return;let e=0,t=-1,n=()=>{let r=Math.round(a()*i);r!==t&&(t=r,c(r)),e=requestAnimationFrame(n)};return e=requestAnimationFrame(n),()=>cancelAnimationFrame(e)},[a,i]);let l=(0,P.useMemo)(()=>{let e=[];return r.forEach((t,n)=>{let r=t.filter(e=>e?.verticalLoadBodyWeight!=null);if(!r.length)return;let i=r.every(e=>e?.verticalLoadQuality===`reference`),a=e.at(-1);a&&a.end===n&&a.reference===i?a.end=n+1:e.push({start:n,end:n+1,reference:i})}),e},[r]),u=(0,P.useMemo)(()=>{let e=[];return r.forEach((t,n)=>{if(!t.some(e=>e!=null)||t.some(e=>e?.verticalLoadBodyWeight!=null))return;let r=e.at(-1);r&&r.end===n?r.end=n+1:e.push({start:n,end:n+1})}),e},[r]),d=l.find(({start:e})=>e>s)??l[0],f=Math.max(1,r.length-1),p=r[s],m=(p??[]).filter(e=>e?.verticalLoadBodyWeight!=null),h=``,g=``;if(m.length){let e=m.every(e=>e?.verticalLoadQuality===`reference`);h=e?`参考`:`推定`,g=e?`bg-amber-400/20 text-amber-300`:`bg-sky-400/20 text-sky-300`}return(0,$.jsxs)(`section`,{"aria-label":`手足の荷重配分`,className:`space-y-2 rounded-xl bg-slate-800/70 p-3`,children:[(0,$.jsxs)(`div`,{className:`flex flex-wrap items-center justify-between gap-x-2`,children:[(0,$.jsx)(`h3`,{className:`font-semibold`,children:`手足の荷重配分（推定）`}),d!==void 0&&o&&(0,$.jsx)(`button`,{type:`button`,className:`min-h-11 rounded-lg bg-slate-700 px-3 text-sm font-semibold`,onClick:()=>o(d.start/i),children:`次の推定場面`})]}),l.length>0?(0,$.jsxs)(`div`,{className:`rounded-lg bg-slate-900 p-2`,children:[(0,$.jsxs)(`div`,{className:`flex justify-between text-xs tabular-nums text-slate-300`,children:[(0,$.jsx)(`span`,{children:`0 秒`}),(0,$.jsxs)(`span`,{className:`flex items-center gap-1.5`,children:[(0,$.jsxs)(`span`,{className:`font-semibold text-white`,children:[(s/i).toFixed(1),` 秒`]}),h&&(0,$.jsx)(`span`,{className:`rounded px-1 py-0.5 text-[10px] font-semibold ${g}`,children:h})]}),(0,$.jsxs)(`span`,{children:[(f/i).toFixed(1),` 秒`]})]}),(0,$.jsxs)(`div`,{className:`relative h-11`,children:[(0,$.jsxs)(`div`,{"aria-hidden":`true`,className:`absolute inset-x-0 top-4 h-3 overflow-hidden rounded-full bg-slate-700`,children:[u.map(({start:e,end:t})=>(0,$.jsx)(`span`,{className:`absolute inset-y-0 min-w-px bg-slate-600`,style:{left:`${100*e/r.length}%`,width:`${100*(t-e)/r.length}%`}},`missing-${e}`)),l.map(({start:e,end:t,reference:n})=>(0,$.jsx)(`span`,{className:`absolute inset-y-0 min-w-px ${n?`bg-amber-400`:`bg-sky-400`}`,style:{left:`${100*e/r.length}%`,width:`${100*(t-e)/r.length}%`}},e))]}),(0,$.jsx)(`input`,{type:`range`,min:0,max:f,value:Math.min(s,f),disabled:!o,"aria-label":`荷重タイムライン`,"aria-valuetext":`${(s/i).toFixed(1)} 秒`,className:`absolute inset-0 m-0 w-full appearance-none bg-transparent focus-visible:outline-accent [&::-moz-range-thumb]:h-5 [&::-moz-range-thumb]:w-2 [&::-moz-range-thumb]:rounded-full [&::-moz-range-thumb]:border-0 [&::-moz-range-thumb]:bg-white [&::-webkit-slider-thumb]:h-5 [&::-webkit-slider-thumb]:w-2 [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-white`,onChange:e=>o?.(Number(e.currentTarget.value)/i)})]}),(0,$.jsxs)(`p`,{className:`flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-300`,children:[(0,$.jsx)(`span`,{className:`text-sky-300`,children:`● 推定`}),(0,$.jsx)(`span`,{className:`text-amber-300`,children:`● 参考`}),(0,$.jsx)(`span`,{className:`text-slate-500`,children:`○ 接触なし`}),(0,$.jsx)(`span`,{className:`text-slate-400`,children:`● 推定値なし`})]})]}):(0,$.jsx)(`p`,{className:`text-sm text-slate-300`,children:`この動画には荷重を推定できた場面がありません。`}),(0,$.jsx)(`div`,{className:`grid grid-cols-2 gap-2`,children:t.map((t,r)=>{let i=p?.[r],a=i?.verticalLoadBodyWeight,o=a!=null&&i?.verticalLoadQuality===`reference`;return(0,$.jsxs)(`div`,{className:`rounded-lg bg-slate-900 p-2.5`,children:[(0,$.jsxs)(`div`,{className:`flex items-center justify-between gap-1`,children:[(0,$.jsx)(`span`,{className:`text-sm text-slate-300`,children:t}),(0,$.jsx)(`span`,{className:`font-semibold tabular-nums text-slate-100`,children:n(a)})]}),o&&(0,$.jsx)(`p`,{className:`text-xs text-amber-300`,children:`参考値`}),a==null&&(0,$.jsx)(`p`,{className:`text-xs text-slate-500`,children:i?`推定値なし`:`接触なし`}),(0,$.jsxs)(`div`,{"aria-hidden":`true`,className:`relative mt-1.5 h-1.5 overflow-hidden rounded-full bg-slate-700`,children:[a!=null&&(0,$.jsx)(`div`,{className:`absolute inset-y-0 rounded-full`,style:{backgroundColor:e[r<2?0:1],width:`${Math.min(50,Math.abs(a)*50)}%`,...a<0?{right:`50%`}:{left:`50%`}}}),(0,$.jsx)(`span`,{className:`absolute inset-y-0 left-1/2 w-px bg-slate-400`})]})]},t)})}),(0,$.jsx)(`p`,{className:`text-xs text-slate-400`,children:`鉛直方向の力を体重に対する割合で表示。左は下向き、右は上向き。— は推定値なし、接点がない手足は接触なし。`})]})}function ge({wall:r,bones:i,currentTime:a,onSeek:o,textureBase:c}){let l=(0,P.useRef)(null),u=(0,P.useRef)(null),d=(0,P.useRef)(`推定できません`),f=(0,P.useRef)(null),[h,v]=(0,P.useState)(!1);return(0,P.useEffect)(()=>{let o=l.current;if(!o)return;let h=new se({antialias:!0});h.setPixelRatio(Math.min(2,window.devicePixelRatio||1)),h.domElement.className=`block h-full w-full touch-none`,o.appendChild(h.domElement);let v=new m;v.background=new ne(`#0f172a`),v.add(new re(0xffffff,6583435,1.35));let y=new ae(0xffffff,1.2);y.position.set(2,2,3),v.add(y);let b=pe(r,i),x=new oe;x.setAttribute(`position`,new j(b.vertices.flat(),3)),x.setIndex(b.triangles.flat()),b.uv&&b.texture&&c&&x.setAttribute(`uv`,new j(b.uv.flatMap(([e,t])=>[e,1-t]),2)),x.computeBoundingBox();let S=x.boundingBox??new T,C=S.getSize(new N),w=2/Math.max(1e-6,C.x,C.y,C.z),E=S.getCenter(new N);x.translate(-E.x,-E.y,-E.z),x.scale(w,w,-w);let D=x.getIndex();for(let e=0;e<D.count;e+=3){let t=D.getX(e+1);D.setX(e+1,D.getX(e+2)),D.setX(e+2,t)}x.computeVertexNormals();let O=new te({color:`#64748b`,side:2,flatShading:!0}),k,A=!1;x.getAttribute(`uv`)&&new ee().load(`${c}/${b.texture}`,e=>{if(A)return e.dispose();e.colorSpace=ie,k=e,O.map=e,O.color.set(`#ffffff`),O.flatShading=!1,O.needsUpdate=!0});let M=new g(x,O);v.add(M);let P=new ce;P.setPositions(new Float32Array((p.length+s.length)*6));let F=P.getAttribute(`instanceStart`),I=P.getAttribute(`instanceEnd`);P.instanceCount=0;let L=new le({color:`#ffda72`,linewidth:3.5,depthTest:!1,depthWrite:!1}),R=new fe(P,L);R.frustumCulled=!1,R.renderOrder=1,v.add(R);let z=new _(-1,1,1,-1,.01,20),B={yaw:0,pitch:0,zoom:1},V=1,H=!1,U=Array.from({length:i?.contacts?4:0},(t,n)=>{let r=document.createElement(`span`);r.className=`pointer-events-none absolute size-5 -translate-x-1/2 -translate-y-1/2 rounded-full border-[3px] ring-2 ring-slate-900`;let i=e[n<2?0:1];r.style.borderColor=i,r.style.backgroundColor=i+`66`;let a=document.createElement(`span`);return a.className=`absolute top-1/2 -translate-y-1/2 whitespace-nowrap rounded bg-slate-950 px-1 text-[11px] font-semibold leading-5 tabular-nums text-white ${n%2==0?`right-full mr-1`:`left-full ml-1`}`,r.appendChild(a),r.dataset.contactMarker=``,r.hidden=!0,o.appendChild(r),r}),W=-1,G=()=>{let e=(H?C.z:C.x)*w/2,r=Math.max(C.y*w/2,e/V,.1)*1.17/B.zoom;z.left=-r*V,z.right=r*V,z.top=r,z.bottom=-r,z.updateProjectionMatrix();let a=Math.cos(B.pitch);z.position.set(Math.sin(B.yaw)*a*4,Math.sin(B.pitch)*4,Math.cos(B.yaw)*a*4),z.lookAt(0,0,0),h.render(v,z),U.forEach((e,r)=>{let a=i?.contacts?.[W]?.[r],o=a?.wall;if(e.hidden=!o,!o)return;let s=new N(o[0],o[1],o[2]).sub(E).multiplyScalar(w);s.z*=-1,s.project(z),e.firstElementChild.textContent=`${t[r]} ${n(a?.verticalLoadBodyWeight)}${a?.verticalLoadQuality===`reference`?` 参考`:``}`,e.style.left=(1+s.x)*50+`%`,e.style.top=(1-s.y)*50+`%`})};f.current=e=>{H=e,B.yaw=e?Math.PI/2:0,B.pitch=0,B.zoom=1,G()};let K=h.domElement,q=new Map,J=0,Y=1,X=()=>{let[e,t]=[...q.values()];return Math.hypot(e.clientX-t.clientX,e.clientY-t.clientY)},Z=e=>{K.setPointerCapture(e.pointerId),q.set(e.pointerId,e),q.size===2&&([J,Y]=[Math.max(1,X()),B.zoom])},Q=e=>{let t=q.get(e.pointerId);t&&(q.set(e.pointerId,e),q.size===2?B.zoom=Math.min(4,Math.max(.5,Y*X()/J)):(B.yaw-=(e.clientX-t.clientX)*.01,B.pitch=Math.min(1.4,Math.max(-1.4,B.pitch+(e.clientY-t.clientY)*.01))),G())},ue=e=>q.delete(e.pointerId);K.addEventListener(`pointerdown`,Z),K.addEventListener(`pointermove`,Q),K.addEventListener(`pointerup`,ue),K.addEventListener(`pointercancel`,ue),K.addEventListener(`wheel`,e=>{e.preventDefault(),B.zoom=Math.min(4,Math.max(.5,B.zoom*Math.exp(-e.deltaY*.001))),G()},{passive:!1});let de=new ResizeObserver(()=>{let e=o.getBoundingClientRect();h.setSize(e.width,e.height,!1),V=Math.max(1,e.width)/Math.max(1,e.height),G()});de.observe(o);let $=0;if(i&&a){let e=()=>{let t=Math.round(a()*i.fps);if(t!==W){W=t;let e=i.frames[t],n=0,r=s.filter((e,n)=>i.contacts?.[t]?.[n]?.wall);for(let[t,i]of[...p,...r]){let r=e?.[t],a=e?.[i];r&&a&&(F.setXYZ(n,(r[0]-E.x)*w,(r[1]-E.y)*w,(E.z-r[2])*w),I.setXYZ(n,(a[0]-E.x)*w,(a[1]-E.y)*w,(E.z-a[2])*w),n++)}F.needsUpdate=!0,P.instanceCount=n,o.dataset.boneFrame=String(t);let a=i.hipDistanceM?.[t];d.current=a==null?`推定できません`:`約 ${Math.round(a*20)*5} cm`,u.current&&(u.current.textContent=d.current),G()}$=requestAnimationFrame(e)};e()}return()=>{f.current=null,cancelAnimationFrame($),de.disconnect(),P.dispose(),L.dispose(),x.dispose(),A=!0,M.material.dispose(),k?.dispose(),h.dispose(),U.forEach(e=>e.remove()),K.remove()}},[r,i,a,c]),(0,$.jsxs)(`div`,{className:`space-y-2`,children:[(0,$.jsx)(`div`,{className:`flex gap-2`,"aria-label":`3Dの視点`,children:[!1,!0].map(e=>(0,$.jsx)(`button`,{type:`button`,"aria-pressed":h===e,className:`min-h-11 rounded-lg bg-slate-800 px-4 text-sm aria-pressed:bg-accent aria-pressed:text-slate-950`,onClick:()=>{v(e),f.current?.(e)},children:e?`横から見る`:`全体を見る`},String(e)))}),i?.contacts&&(0,$.jsxs)(`p`,{className:`text-sm text-slate-200`,children:[`推定接触 `,(0,$.jsx)(`span`,{className:`text-[#34f5ba]`,children:`● 手`}),` `,(0,$.jsx)(`span`,{className:`text-[#ff64bd]`,children:`● 足`})]}),i&&(0,$.jsx)(`p`,{className:`text-xs text-amber-300`,children:`黄色の線は動画と同期する推定骨格です。`}),h&&i&&(0,$.jsxs)(`p`,{className:`flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 rounded-lg bg-slate-800/70 px-3 py-2 text-sm text-slate-300`,children:[(0,$.jsx)(`span`,{children:`腰の中心から壁まで（推定）`}),(0,$.jsx)(`output`,{"aria-live":`off`,className:`font-semibold tabular-nums text-slate-50`,ref:e=>{u.current=e,e&&(e.textContent=d.current)}})]}),(0,$.jsx)(`div`,{ref:l,"data-testid":`arch-wall`,className:`relative aspect-[4/3] w-full overflow-hidden rounded-xl bg-slate-900`,role:`img`,"aria-label":`Mac で解析した壁の 3D 表示（三角形 ${r.triangles.length} 枚）。ドラッグで回転、ピンチで拡大`}),i?.contacts&&(0,$.jsx)(he,{contacts:i.contacts,fps:i.fps,currentTime:a,onSeek:o}),h&&i?.hipDistanceM?.some(e=>e!==null)&&(0,$.jsx)(me,{distances:i.hipDistanceM,fps:i.fps,currentTime:a,onSeek:o})]})}export{ge as default};