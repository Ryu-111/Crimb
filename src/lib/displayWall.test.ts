import { describe, expect, it } from 'vitest'
import { displayWall } from './displayWall'

const wall = {
  vertices: [[0, 0, 2], [1, 0, 2], [0, 1, 2], [1, 1, 2], [100, 1, 2], [200, 1, 2]],
  triangles: [[0, 1, 2], [1, 3, 2], [1, 4, 3]],
}

describe('displayWall', () => {
  it('drops long triangles and compacts unused vertices without changing the input', () => {
    expect(displayWall(wall)).toEqual({
      vertices: [[0, 0, 2], [1, 0, 2], [0, 1, 2], [1, 1, 2]],
      triangles: [[0, 1, 2], [1, 3, 2]],
    })
    expect(wall.vertices).toHaveLength(6)
    expect(wall.triangles).toHaveLength(3)
  })

  it('keeps uv aligned with the compacted vertices', () => {
    const uv = wall.vertices.map((_, i) => [i / 10, 0])
    const shown = displayWall({ ...wall, uv, texture: 'texture.jpg' })
    expect(shown.uv).toEqual([[0, 0], [0.1, 0], [0.2, 0], [0.3, 0]])
    expect(shown.texture).toBe('texture.jpg')
  })

  it('keeps the wall near the climb and tolerates a track outside its projection', () => {
    const displayInput = {
      vertices: [...wall.vertices.slice(0, 4), ...wall.vertices.slice(0, 4).map(([x, y, z]) => [x! + 3, y!, z!])],
      triangles: [[0, 1, 2], [1, 3, 2], [4, 5, 6], [5, 7, 6]],
    }
    const track = (left: number) => ({
      fps: 15,
      frames: Array.from({ length: 17 }, () => [[left, 0, 2], [left + 1, 1, 2]]),
    })
    expect(displayWall(displayInput, track(0)).vertices).toEqual(displayInput.vertices.slice(0, 4))
    expect(displayWall(displayInput, track(20))).toEqual(displayInput)
  })
})
