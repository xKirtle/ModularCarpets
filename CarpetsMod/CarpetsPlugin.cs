using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using BepInEx;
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
    /// For every texture "carpet_&lt;design&gt;" in the embedded AssetBundle, and for every carpet
    /// shape (flat 2x2 tile, stone-stair runner), one piece "Carpet_&lt;Shape&gt;_&lt;design&gt;" is made by
    /// cloning the vanilla straw rug and swapping in our model, collider and snap points. That
    /// way health, comfort, burning, sounds and effects behave exactly like a vanilla rug.
    /// Adding a design only needs a new texture in the Unity project.
    /// </summary>
    [BepInPlugin(PluginGuid, PluginName, PluginVersion)]
    [BepInDependency(Jotunn.Main.ModGuid)]
    [NetworkCompatibility(CompatibilityLevel.EveryoneMustHaveMod, VersionStrictness.Minor)]
    internal class CarpetsPlugin : BaseUnityPlugin
    {
        public const string PluginGuid = "modularcarpets.valheim";
        public const string PluginName = "Modular Carpets";
        public const string PluginVersion = "0.1.0";

        private const string BundleResource = "carpets";
        private const string TemplatePrefab = "rug_straw";
        private const string TexturePrefix = "carpet_";
        private const string NormalSuffix = "_normal";

        private sealed class Shape
        {
            public string Asset;
            public string Label;
            public RequirementConfig[] Cost;
        }

        // Placeholder recipes; tune later (or move into BepInEx config entries).
        private static readonly Shape[] Shapes =
        {
            new Shape
            {
                Asset = "Carpet_Floor_2x2", Label = "carpet",
                Cost = new[] { new RequirementConfig("LeatherScraps", 4, 0, true) },
            },
            new Shape
            {
                Asset = "Carpet_Stair", Label = "stair runner",
                Cost = new[] { new RequirementConfig("LeatherScraps", 6, 0, true) },
            },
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

            Texture2D[] textures = _bundle.LoadAllAssets<Texture2D>();
            var byName = textures.ToDictionary(t => t.name);
            int count = 0;

            foreach (Texture2D albedo in textures.Where(IsDesignTexture).OrderBy(t => t.name))
            {
                string design = albedo.name.Substring(TexturePrefix.Length);
                byName.TryGetValue(albedo.name + NormalSuffix, out Texture2D normal);

                // Keep the vanilla rug shader (Custom/Rug) so lighting, wetness and fading match.
                var material = new Material(baseMaterial) { name = albedo.name };
                material.SetTexture("_MainTex", albedo);
                material.SetTexture("_BumpMap", normal != null ? normal : flatNormal);

                foreach (Shape shape in Shapes)
                {
                    if (AddPiece(template, shape, design, material))
                        count++;
                }
            }
            Logger.LogInfo($"Registered {count} carpet pieces");
        }

        private bool AddPiece(GameObject template, Shape shape, string design, Material material)
        {
            var source = _bundle.LoadAsset<GameObject>(shape.Asset);
            if (source == null)
            {
                Logger.LogError($"Prefab '{shape.Asset}' missing from bundle");
                return false;
            }

            GameObject prefab = PrefabManager.Instance.CreateClonedPrefab($"{shape.Asset}_{design}", template);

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
                Name = $"{Title(design)} {shape.Label}",
                Description = $"A {design.Replace('_', ' ')} {shape.Label}.",
                PieceTable = "Hammer",
                Category = "Furniture",
                CraftingStation = "piece_workbench",
                Requirements = shape.Cost,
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

        private static bool IsDesignTexture(Texture2D t) =>
            t.name.StartsWith(TexturePrefix) && !t.name.EndsWith(NormalSuffix);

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
