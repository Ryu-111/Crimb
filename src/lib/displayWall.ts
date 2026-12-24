import type { ArchWall, WallBones } from './arch'

/** Keep the mesh around the climb and drop slivers across depth discontinuities. */
export function displayWall(wall: ArchWall, bones?: WallBones): ArchWall {
  const xs: number[] = []
  const ys: number[] = []
  for (const frame of bones?.frames ?? []) {
    for (const point of frame) {
      if (!point || point[2]! <= 0) continue
      xs.push(point[0]! / point[2]!)
      ys.push(point[1]! / point[2]!)
    }
  }

  const inside = new Uint8Array(wall.vertices.length)
  if (xs.length >= 32) {
    const range = (values: number[]) => {
      values.sort((a, b) => a - b)
      const lo = values[Math.floor((values.length - 1) * 0.01)]!
      const hi = values[Math.ceil((values.length - 1) * 0.99)]!
      const margin = Math.max(0.08, (hi - lo) * 0.23)
      return [lo - margin, hi + margin] as const
    }
    const [left, right] = range(xs)
    const [bottom, top] = range(ys)
    wall.vertices.forEach(([x, y, z], index) => {
      if (z! > 0 && x! / z! >= left && x! / z! <= right && y! / z! >= bottom && y! / z! <= top) inside[index] = 1
    })
  } else {
    inside.fill(1)
  }

  const edgeLengths = wall.triangles.map(([a, b, c]) => {
    const [p, q, r] = [wall.vertices[a!]!, wall.vertices[b!]!, wall.vertices[c!]!]
    const length = (u: number[], v: number[]) => Math.hypot(u[0]! - v[0]!, u[1]! - v[1]!, u[2]! - v[2]!)
    return Math.max(length(p, q), length(q, r), length(r, p))
  })
  const sorted = [...edgeLengths].sort((a, b) => a - b)
  const limit = sorted[Math.floor(sorted.length / 2)]! * 5
  if (!(limit > 0)) return wall
  const candidates = wall.triangles.filter((triangle, i) =>
    edgeLengths[i]! <= limit && triangle.every((vertex) => inside[vertex]),
  )
  // Older tracks may use a different projection. Use the full region if their bounds discard almost all of the mesh.
  const triangles = candidates.length >= Math.max(1, wall.triangles.length * 0.1)
    ? candidates
    : wall.triangles.filter((_, i) => edgeLengths[i]! <= limit)

  const parent = Int32Array.from(wall.vertices, (_, i) => i)
  const find = (vertex: number) => {
    while (parent[vertex] !== vertex) {
      parent[vertex] = parent[parent[vertex]!]!
      vertex = parent[vertex]!
    }
    return vertex
  }
  for (const [a, b, c] of triangles) {
    const root = find(a!)
    parent[find(b!)] = root
    parent[find(c!)] = root
  }
  const counts = new Map<number, number>()
  for (const [a] of triangles) {
    const root = find(a!)
    counts.set(root, (counts.get(root) ?? 0) + 1)
  }
  const largest = [...counts.values()].reduce((max, n) => Math.max(max, n), 0)
  const vertices: number[][] = []
  const uv: number[][] = []
  const remap = new Map<number, number>()
  const visible = triangles.filter(([a]) => counts.get(find(a!))! >= largest * 0.07)
    .map((triangle) => triangle.map((vertex) => {
      const index = remap.get(vertex)
      if (index !== undefined) return index
      remap.set(vertex, vertices.length)
      vertices.push(wall.vertices[vertex]!)
      if (wall.uv) uv.push(wall.uv[vertex]!)
      return vertices.length - 1
    }))
  if (!visible.length) return wall
  return wall.uv ? { vertices, triangles: visible, uv, texture: wall.texture } : { vertices, triangles: visible }
}
