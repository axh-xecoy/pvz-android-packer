package com.winlator.renderer.material;

public class WindowMaterial extends ShaderMaterial {
    public final Uniforms uniforms = new Uniforms();

    public static class Uniforms {
        public final Uniform xform = new Uniform("xform");
        public final Uniform viewSize = new Uniform("viewSize");
        public final Uniform texture = new Uniform("texture");
        public final Uniform noAlpha = new Uniform("noAlpha");
        public final Uniform flipY = new Uniform("flipY");
        public final Uniform swapRB = new Uniform("swapRB");
    }

    @Override
    protected String getVertexShader() {
        return String.join("\n",
            "uniform float xform[6];",
            "uniform vec2 viewSize;",
            "uniform bool flipY;",

            "in vec2 position;",
            "out vec2 vUV;",

            "void main() {",
                "vUV = vec2(position.x, flipY ? (1.0 - position.y) : position.y);",
                "vec2 transformedPos = applyXForm(position, xform);",
                "gl_Position = vec4(2.0 * transformedPos.x / viewSize.x - 1.0, 1.0 - 2.0 * transformedPos.y / viewSize.y, 0.0, 1.0);",
            "}"
        );
    }

    @Override
    protected String getFragmentShader() {
        return String.join("\n",
            "precision mediump float;",

            "uniform sampler2D windowTexture;",
            "uniform float noAlpha;",
            "uniform bool swapRB;",
            "in vec2 vUV;",

            "layout(location = 0) out vec4 outFragColor;",

            "void main() {",
                "vec4 texelColor = texture(windowTexture, vUV);",
                // Vortek(Vulkan) 的交换链常是 B8G8R8A8，落到 GLES 采样时 R/B 会反，
                // 表现为「天空变粉」这类色偏。这里按纹理来源决定是否交换。
                "vec3 rgb = swapRB ? texelColor.bgr : texelColor.rgb;",
                "outFragColor = vec4(rgb, max(texelColor.a, noAlpha));",
            "}"
        );
    }
}
