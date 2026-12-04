using System;

namespace Carpets
{
    /// <summary>
    /// A small thread-safe DXT1 (BC1) encoder, so textures can be compressed on worker threads
    /// (Unity's Texture2D.Compress only runs on the main thread). Per 4 x 4 block: the endpoints
    /// are the extreme pixels along the colours' principal axis (as in stb_dxt), each pixel takes
    /// the palette colour nearest its projection onto the endpoint line. Carpet blocks mostly hold one or two colours with
    /// brightness noise, which this fits well.
    /// </summary>
    internal static class Dxt1
    {
        /// <summary>Bytes of DXT1 data for a w x h image.</summary>
        public static int Size(int w, int h) => (w + 3) / 4 * ((h + 3) / 4) * 8;

        /// <summary>RGB24 pixels to DXT1 blocks in <paramref name="output"/> from <paramref name="offset"/>;
        /// returns the bytes written. <paramref name="block"/> (48) and <paramref name="pal"/> (6) are
        /// scratch, passed in so the encoder doesn't allocate.</summary>
        public static int Encode(byte[] rgb, int w, int h, byte[] output, int offset, int[] block, int[] pal)
        {
            int bw = (w + 3) / 4, bh = (h + 3) / 4;
            for (int by = 0; by < bh; by++)
            {
                for (int bx = 0; bx < bw; bx++)
                {
                    for (int i = 0; i < 16; i++)
                    {
                        int x = Math.Min(bx * 4 + (i & 3), w - 1), y = Math.Min(by * 4 + (i >> 2), h - 1);
                        int p = (y * w + x) * 3;
                        block[i * 3] = rgb[p];
                        block[i * 3 + 1] = rgb[p + 1];
                        block[i * 3 + 2] = rgb[p + 2];
                    }
                    EncodeBlock(block, pal, output, offset + (by * bw + bx) * 8);
                }
            }
            return bw * bh * 8;
        }

        private static void EncodeBlock(int[] px, int[] pal, byte[] output, int at)
        {
            // Mean and covariance.
            float mr = 0, mg = 0, mb = 0;
            for (int i = 0; i < 16; i++)
            {
                mr += px[i * 3];
                mg += px[i * 3 + 1];
                mb += px[i * 3 + 2];
            }
            mr /= 16f; mg /= 16f; mb /= 16f;
            float rr = 0, rg = 0, rb = 0, gg = 0, gb = 0, bb = 0;
            for (int i = 0; i < 16; i++)
            {
                float r = px[i * 3] - mr, g = px[i * 3 + 1] - mg, b = px[i * 3 + 2] - mb;
                rr += r * r; rg += r * g; rb += r * b;
                gg += g * g; gb += g * b; bb += b * b;
            }

            // Principal axis by power iteration, starting from the luminance direction.
            float ar = 0.30f, ag = 0.59f, ab = 0.11f;
            for (int it = 0; it < 4; it++)
            {
                float nr = rr * ar + rg * ag + rb * ab;
                float ng = rg * ar + gg * ag + gb * ab;
                float nb = rb * ar + gb * ag + bb * ab;
                float len = Math.Max(Math.Abs(nr), Math.Max(Math.Abs(ng), Math.Abs(nb)));
                if (len < 1e-6f)
                    break;                              // flat block: any axis will do
                ar = nr / len; ag = ng / len; ab = nb / len;
            }

            // Extreme pixels along the axis become the endpoints.
            int lo = 0, hi = 0;
            float min = float.MaxValue, max = float.MinValue;
            for (int i = 0; i < 16; i++)
            {
                float d = px[i * 3] * ar + px[i * 3 + 1] * ag + px[i * 3 + 2] * ab;
                if (d < min) { min = d; lo = i; }
                if (d > max) { max = d; hi = i; }
            }
            int c0 = To565(px[hi * 3], px[hi * 3 + 1], px[hi * 3 + 2]);
            int c1 = To565(px[lo * 3], px[lo * 3 + 1], px[lo * 3 + 2]);
            if (c0 < c1)
            {
                int t = c0; c0 = c1; c1 = t;
            }

            uint indices = 0;
            if (c0 != c1)                               // c0 > c1: four-colour mode
            {
                // The four palette colours lie on the line c1 -> c0 at 0, 1/3, 2/3, 1; project each
                // pixel onto it and round to the nearest (as stb_dxt does).
                From565(c0, pal, 0);
                From565(c1, pal, 3);
                int dr = pal[0] - pal[3], dg = pal[1] - pal[4], db = pal[2] - pal[5];
                int len = dr * dr + dg * dg + db * db;
                for (int i = 0; i < 16; i++)
                {
                    int t6 = 6 * ((px[i * 3] - pal[3]) * dr + (px[i * 3 + 1] - pal[4]) * dg + (px[i * 3 + 2] - pal[5]) * db);
                    uint index = t6 < len ? 1u : t6 < 3 * len ? 3u : t6 < 5 * len ? 2u : 0u;
                    indices |= index << (i * 2);
                }
            }
            output[at] = (byte)c0;
            output[at + 1] = (byte)(c0 >> 8);
            output[at + 2] = (byte)c1;
            output[at + 3] = (byte)(c1 >> 8);
            output[at + 4] = (byte)indices;
            output[at + 5] = (byte)(indices >> 8);
            output[at + 6] = (byte)(indices >> 16);
            output[at + 7] = (byte)(indices >> 24);
        }

        private static int To565(int r, int g, int b) =>
            ((r * 31 + 127) / 255 << 11) | ((g * 63 + 127) / 255 << 5) | ((b * 31 + 127) / 255);

        private static void From565(int c, int[] pal, int at)
        {
            int r = (c >> 11) & 31, g = (c >> 5) & 63, b = c & 31;
            pal[at] = (r << 3) | (r >> 2);
            pal[at + 1] = (g << 2) | (g >> 4);
            pal[at + 2] = (b << 3) | (b >> 2);
        }
    }
}
