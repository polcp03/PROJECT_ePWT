/* The A* search of kroute.py (_search), in C: same moves, same costs, about 15 times faster.
   Optional: without the compiled file kroute.py uses its own Python version.
   Build with the compiler that comes with MATLAB: python kroute.py build  */
#include <stdlib.h>
#include <string.h>

int __stdcall DllMain(void *module, unsigned long reason, void *reserved) { return 1; }

static const int DX[8] = {1, 1, 0, -1, -1, -1, 0, 1};
static const int DY[8] = {0, 1, 1, 1, 0, -1, -1, -1};
static const int DC[8] = {10, 14, 10, 14, 10, 14, 10, 14};

typedef struct { float f, g; int s; } Node;
static Node *heap;
static int hn, hcap;

static int push(float f, float g, int s) {
  int i, p;
  if (hn == hcap) {
    Node *bigger = (Node *)realloc(heap, sizeof(Node) * hcap * 2);
    if (!bigger) return 0;
    heap = bigger;
    hcap *= 2;
  }
  i = hn++;
  while (i > 0) {
    p = (i - 1) / 2;
    if (heap[p].f <= f) break;
    heap[i] = heap[p];
    i = p;
  }
  heap[i].f = f; heap[i].g = g; heap[i].s = s;
  return 1;
}

static Node pop(void) {
  Node top = heap[0], last = heap[--hn];
  int i = 0, c;
  while ((c = 2 * i + 1) < hn) {
    if (c + 1 < hn && heap[c + 1].f < heap[c].f) c++;
    if (last.f <= heap[c].f) break;
    heap[i] = heap[c];
    i = c;
  }
  heap[i] = last;
  return top;
}

static float guess(int i, int j, const int *cen, int nc) {
  int k, m = 1 << 30, dx, dy, v;
  for (k = 0; k < nc; k++) {
    dx = abs(i - cen[2 * k]); dy = abs(j - cen[2 * k + 1]);
    v = dx > dy ? 10 * dx + 4 * dy : 10 * dy + 4 * dx;
    if (v < m) m = v;
  }
  return (float)m;
}

/* State = cell * 9 + direction (8 = none). Cell = (layer * nx + i) * ny + j.
   Returns the number of cells written to out (goal first), 0 = no path, -1 = no memory. */
__declspec(dllexport) int ksearch(int nx, int ny, const unsigned char *hard, const unsigned char *via_hard,
                                  const float *cost, const float *via_pen, const unsigned char *goal,
                                  const int *tree, int nt, const int *cen, int nc, const int *box,
                                  int bottom_cost, int via_cost, int turn_cost, int *out, int max_out) {
  int layer = nx * ny, cells = 2 * layer, k, n = 0, result = 0;
  float *best = (float *)malloc(sizeof(float) * cells * 9);
  int *prev = (int *)malloc(sizeof(int) * cells * 9);
  hcap = 1 << 16; hn = 0;
  heap = (Node *)malloc(sizeof(Node) * hcap);
  if (!best || !prev || !heap) { result = -1; goto done; }
  for (k = 0; k < cells * 9; k++) { best[k] = 1e30f; prev[k] = -1; }
  for (k = 0; k < nt; k++) {
    int c = tree[k], ij = c % layer;
    best[c * 9 + 8] = 0;
    if (!push(guess(ij / ny, ij % ny, cen, nc), 0, c * 9 + 8)) { result = -1; goto done; }
  }
  while (hn) {
    Node q = pop();
    int c = q.s / 9, d = q.s % 9, l = c / layer, ij = c % layer, i = ij / ny, j = ij % ny;
    if (q.g > best[q.s]) continue;
    if (goal[c]) {
      int s = q.s;
      while (s >= 0 && n < max_out) { out[n++] = s / 9; s = prev[s]; }
      result = n;
      goto done;
    }
    for (k = 0; k < 8; k++) {
      int a = i + DX[k], b = j + DY[k], t, tc;
      float ng;
      if (a < box[0] || b < box[1] || a > box[2] || b > box[3]) continue;
      tc = (l * nx + a) * ny + b;
      if (hard[tc] && !goal[tc]) continue;
      if (DX[k] && DY[k] && (hard[(l * nx + a) * ny + j] || hard[(l * nx + i) * ny + b])) continue;
      ng = q.g + DC[k] * (l ? bottom_cost : 1) + cost[tc];
      if (d != 8 && d != k) ng += turn_cost;
      t = tc * 9 + k;
      if (ng < best[t]) {
        best[t] = ng; prev[t] = q.s;
        if (!push(ng + guess(a, b, cen, nc), ng, t)) { result = -1; goto done; }
      }
    }
    if (!via_hard[ij]) {
      int tc = (1 - l) * layer + ij, t = tc * 9 + 8;
      float ng = q.g + via_cost + cost[tc] + via_pen[ij];
      if (ng < best[t]) {
        best[t] = ng; prev[t] = q.s;
        if (!push(ng + guess(i, j, cen, nc), ng, t)) { result = -1; goto done; }
      }
    }
  }
done:
  free(best); free(prev); free(heap);
  return result;
}
