#version 440
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float upright;     // 1: the ruler runs down (line at the left), 0: to the right (line at the bottom)
    vec2 size;         // of the item, in pixels
    vec4 lineColor;    // the line itself and the long ticks
    vec4 tickColor;    // the short ones
    float interval;    // from one tick to the next
    float offset;      // where on the whole ruler this piece of it starts
    float shortTick;
    float longTick;
    float fadeFrom;    // from here to the end it fades out
};

// A hairline with a tick every `interval` pixels, every fifth one longer (see Views/Ruler.qml).
void main() {
    vec2 p = qt_TexCoord0 * size;
    float along = upright > 0.5 ? p.y : p.x;
    float across = upright > 0.5 ? p.x : size.y - p.y;

    float place = along + offset;
    float number = floor(place / interval);
    bool onTick = place - number * interval < 1.0;
    bool isLong = mod(number, 5.0) < 0.5;

    vec4 c = vec4(0.0);
    if (across < 1.0) c = lineColor;
    else if (onTick && across < (isLong ? longTick : shortTick)) c = isLong ? lineColor : tickColor;

    float end = upright > 0.5 ? size.y : size.x;
    float strength = along <= fadeFrom ? 1.0 : max(0.0, 1.0 - (along - fadeFrom) / max(1.0, end - fadeFrom));
    fragColor = c * strength * qt_Opacity;
}
