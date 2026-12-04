using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using BepInEx;
using HarmonyLib;
using Jotunn.Configs;
using Jotunn.Entities;
using Jotunn.Managers;
using Jotunn.Utils;
using UnityEngine;

namespace Carpets
{
    /// <summary>
    /// Adds modular carpet pieces to the hammer.
    ///
    /// The embedded AssetBundle holds one prefab per mesh (2x2 / 4x2 floor, stair runner)
    /// and, per design, one composed texture per piece kind: "carpet_&lt;design&gt;__&lt;kind&gt;".
    /// Each <see cref="Variant"/> pairs a mesh with a kind; every design gets every variant whose
    /// texture exists. A piece is made by cloning the vanilla straw rug and swapping in our model,
    /// collider and snap points, so health, comfort, burning, sounds and effects behave exactly
    /// like a vanilla rug. Pieces go to their own "Carpets" hammer tab.
    /// </summary>
    [BepInPlugin(PluginGuid, PluginName, PluginVersion)]
    [BepInDependency(Jotunn.Main.ModGuid)]
    [NetworkCompatibility(CompatibilityLevel.EveryoneMustHaveMod, VersionStrictness.Minor)]
    internal class CarpetsPlugin : BaseUnityPlugin
    {
        public const string PluginGuid = "modularcarpets.valheim";
        public const string PluginName = "Modular Carpets";
        public const string PluginVersion = "0.5.0";

        private const string BundleResource = "carpets";
        private const string TemplatePrefab = "rug_straw";
        private const string TexturePrefix = "carpet_";
        private const string KindSeparator = "__";
        private const string Category = "Carpets";

        private sealed class Variant
        {
            public readonly string Asset;    // mesh prefab in the bundle
            public readonly string Kind;     // texture kind, see KINDS in make_carpets.py
            public readonly string Label;
            public readonly int Scraps;      // placeholder recipe: leather scraps

            public Variant(string asset, string kind, string label, int scraps)
            {
                Asset = asset;
                Kind = kind;
                Label = label;
                Scraps = scraps;
            }
        }

        // Order = order in the hammer tab. Recipes are placeholders (could become config entries).
        private static readonly Variant[] Variants =
        {
            new Variant("Carpet_Floor_2x2", "straight", "carpet", 4),
            new Variant("Carpet_Floor_2x2", "end", "carpet end", 4),
            new Variant("Carpet_Floor_2x2", "corner", "carpet corner", 4),
            new Variant("Carpet_Floor_2x2", "tee", "carpet T-junction", 4),
            new Variant("Carpet_Floor_2x2", "cross", "carpet crossing", 4),
            // Modular pieces: combine them to build carpets of any width.
            new Variant("Carpet_Floor_2x2", "edge", "carpet edge", 4),
            new Variant("Carpet_Floor_2x2", "outer_corner", "carpet outer corner", 4),
            // edge + inner-corner square; left/right as seen from the border, looking into the carpet
            new Variant("Carpet_Floor_2x2", "edge_inner_se", "carpet edge, inner corner left", 4),
            new Variant("Carpet_Floor_2x2", "edge_inner_ne", "carpet edge, inner corner right", 4),
            new Variant("Carpet_Floor_2x2", "fill", "carpet fill", 4),
            new Variant("Carpet_Floor_4x2", "reducer", "wide-to-narrow reducer", 8),
            new Variant("Carpet_Stair", "straight", "stair runner", 6),
            // left/right as seen walking up the stairs (stairs can't be mirrored by rotation)
            new Variant("Carpet_Stair", "edge_mirror", "stair runner, left edge", 6),
            new Variant("Carpet_Stair", "edge", "stair runner, right edge", 6),
            new Variant("Carpet_Stair", "fill", "stair runner, fill", 6),
        };

        private AssetBundle _bundle;

        private void Awake()
        {
            _bundle = LoadEmbeddedBundle(BundleResource);
            if (_bundle == null)
            {
                Logger.LogError($"Embedded AssetBundle '{BundleResource}' not found");
                return;
            }
            PrefabManager.OnVanillaPrefabsAvailable += AddPieces;
            new Harmony(PluginGuid).PatchAll(typeof(CarpetsPlugin).Assembly);
        }

        private void AddPieces()
        {
            PrefabManager.OnVanillaPrefabsAvailable -= AddPieces;

            GameObject template = PrefabManager.Instance.GetPrefab(TemplatePrefab);
            if (template == null)
            {
                Logger.LogError($"Vanilla template '{TemplatePrefab}' not found");
                return;
            }
            Material baseMaterial = template.GetComponentInChildren<MeshRenderer>(true).sharedMaterial;
            Texture2D flatNormal = CreateFlatNormalMap();

            // carpet_<design>__<kind>  ->  textures[design][kind]
            var textures = _bundle.LoadAllAssets<Texture2D>()
                .Where(t => t.name.StartsWith(TexturePrefix) && t.name.Contains(KindSeparator))
                .GroupBy(t => t.name.Substring(TexturePrefix.Length, t.name.IndexOf(KindSeparator) - TexturePrefix.Length))
                .ToDictionary(g => g.Key, g => g.ToDictionary(t => t.name.Substring(t.name.IndexOf(KindSeparator) + KindSeparator.Length)));
            int count = 0;

            foreach (string design in textures.Keys.OrderBy(d => d))
            {
                // One material per kind, keeping the vanilla rug shader (Custom/Rug) so lighting,
                // wetness and fading match vanilla rugs.
                var materials = new Dictionary<string, Material>();
                foreach (var pair in textures[design])
                {
                    var material = new Material(baseMaterial) { name = $"{TexturePrefix}{design}{KindSeparator}{pair.Key}" };
                    material.SetTexture("_MainTex", pair.Value);
                    material.SetTexture("_BumpMap", flatNormal);
                    materials[pair.Key] = material;
                }

                foreach (Variant variant in Variants)
                {
                    if (!materials.TryGetValue(variant.Kind, out Material material))
                    {
                        Logger.LogWarning($"Design '{design}' has no '{variant.Kind}' texture; skipping {variant.Label}");
                        continue;
                    }
                    if (AddPiece(template, variant, design, material))
                        count++;
                }
            }
            Logger.LogInfo($"Registered {count} carpet pieces from {textures.Count} design(s)");
        }

        private bool AddPiece(GameObject template, Variant variant, string design, Material material)
        {
            var source = _bundle.LoadAsset<GameObject>(variant.Asset);
            if (source == null)
            {
                Logger.LogError($"Prefab '{variant.Asset}' missing from bundle");
                return false;
            }

            // Prefab names are saved in worlds: renaming one makes placed pieces vanish.
            string prefabName = $"{variant.Asset}_{variant.Kind}_{design}";
            GameObject prefab = PrefabManager.Instance.CreateClonedPrefab(prefabName, template);

            // Replace the straw rug's model and collider with ours.
            foreach (Transform child in prefab.transform.Cast<Transform>().ToList())
                DestroyImmediate(child.gameObject);
            foreach (Transform child in source.transform)
            {
                GameObject copy = Instantiate(child.gameObject, prefab.transform, false);
                copy.name = child.name;
            }

            var renderer = prefab.transform.Find("model").GetComponent<MeshRenderer>();
            renderer.sharedMaterial = material;

            // The vanilla rug's LODGroup pointed at the renderer we just removed.
            LODGroup lod = prefab.GetComponent<LODGroup>();
            if (lod != null)
                lod.SetLODs(new[] { new LOD(0.02f, new Renderer[] { renderer }) });

            var config = new PieceConfig
            {
                Name = $"{Title(design)} {variant.Label}",
                Description = $"A {design.Replace('_', ' ')} {variant.Label}.",
                PieceTable = "Hammer",
                Category = Category,
                CraftingStation = "piece_workbench",
                Requirements = new[] { new RequirementConfig("LeatherScraps", variant.Scraps, 0, true) },
            };
            Sprite icon = RenderManager.Instance.Render(prefab, RenderManager.IsometricRotation);
            if (icon != null)
                config.Icon = icon;

            PieceManager.Instance.AddPiece(new CustomPiece(prefab, false, config));
            return true;
        }

        // Load from a byte copy, not from the resource stream: a chunk-compressed bundle reads its
        // stream lazily, and a stream that is already closed crashed Unity (bogus allocation size).
        private static AssetBundle LoadEmbeddedBundle(string resourceName)
        {
            using (Stream stream = typeof(CarpetsPlugin).Assembly.GetManifestResourceStream(resourceName))
            {
                if (stream == null)
                    return null;
                var bytes = new byte[stream.Length];
                int read = 0;
                while (read < bytes.Length)
                {
                    int n = stream.Read(bytes, read, bytes.Length - read);
                    if (n <= 0)
                        break;
                    read += n;
                }
                return AssetBundle.LoadFromMemory(bytes);
            }
        }

        private static string Title(string design) =>
            CultureInfo.InvariantCulture.TextInfo.ToTitleCase(design.Replace('_', ' '));

        private static Texture2D CreateFlatNormalMap()
        {
            var tex = new Texture2D(4, 4, TextureFormat.RGBA32, false, true) { name = "carpet_flat_normal" };
            tex.SetPixels(Enumerable.Repeat(new Color(0.5f, 0.5f, 1f, 1f), 16).ToArray());
            tex.Apply(false, true);
            return tex;
        }
    }
}
