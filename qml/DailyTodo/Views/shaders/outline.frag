#version 440
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float side;        // of the square the stroke's centre line follows, in pixels
    float radius;      // of its corners
    float thickness;   // of the stroke
    vec2 size;         // of the item
    float value;       // 0..1: how far it is filled, clockwise from the top centre
    float pixel;       // one pixel of the screen
    vec4 trackColor;
    vec4 color;
};

const float HALF_PI = 1.5707963;

// How far along the outline (clockwise from the top centre) the point of it nearest to p is.
// p: from the centre, y up. s: half a straight edge.
float along(vec2 p, float s, float quarter) {
    vec2 q = abs(p);
    float a;
    if (q.x > s && q.y > s) a = s + radius * atan(q.x - s, q.y - s);
    else if (q.y > q.x) a = min(q.x, s);
    else a = s + radius * HALF_PI + s - min(q.y, s);
    if (p.x >= 0.0) return p.y >= 0.0 ? a : 2.0 * quarter - a;
    return p.y >= 0.0 ? 4.0 * quarter - a : 2.0 * quarter + a;
}

// The other way round: the point at distance a.
vec2 pointAt(float a, float s, float quarter) {
    float turn = floor(a / quarter);
    float b = a - turn * quarter;
    float h = s + radius;
    vec2 p;
    if (b < s) p = vec2(b, h);
    else if (b < s + radius * HALF_PI) {
        float t = (b - s) / max(radius, 0.001);
        p = vec2(s + radius * sin(t), s + radius * cos(t));
    } else p = vec2(h, s - (b - s - radius * HALF_PI));
    // a quarter turn clockwise for every quarter passed
    if (turn > 2.5) return vec2(-p.y, p.x);
    if (turn > 1.5) return -p;
    if (turn > 0.5) return vec2(p.y, -p.x);
    return p;
}

float cover(float distance) { return clamp(0.5 - distance / pixel, 0.0, 1.0); }

// A rounded square's outline that fills up clockwise (see Views/ProgressOutline.qml).
void main() {
    vec2 p = (qt_TexCoord0 - 0.5) * size;
    p.y = -p.y;
    float s = side * 0.5 - radius;
    float quarter = 2.0 * s + radius * HALF_PI;

    vec2 q = abs(p) - vec2(s);
    float edge = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - radius;
    float stroke = abs(edge) - thickness * 0.5;

    vec4 c = trackColor * cover(stroke);
    if (value > 0.001) {
        float end = value * 4.0 * quarter;
        float filled = 0.0;
        if (value >= 0.999 || along(p, s, quarter) <= end) filled = cover(stroke);
        // round ends
        filled = max(filled, cover(length(p - vec2(0.0, side * 0.5)) - thickness * 0.5));
        filled = max(filled, cover(length(p - pointAt(min(end, 3.9999 * quarter), s, quarter)) - thickness * 0.5));
        vec4 over = color * filled;
        c = over + c * (1.0 - over.a);
    }
    fragColor = c * qt_Opacity;
}
