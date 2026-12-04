using System.Globalization;
using System.IO;
using System.Linq;
using BepInEx;
using BepInEx.Configuration;
using HarmonyLib;
using Jotunn.Configs;
using Jotunn.Entities;
using Jotunn.Managers;
using Jotunn.Utils;
using UnityEngine;

namespace Carpets
{
    /// <summary>
    /// Adds modular carpet pieces to the hammer: every pattern comes as the full set of piece
    /// kinds, and the player picks the colour while building (a key cycles through the colours of
    /// the crafting materials they have found; see designs/palettes.txt).
    ///
    /// The embedded AssetBundle holds one prefab per mesh (2x2 / 4x2 floor, stair runner) and,
    /// per pattern, one colour-role mask per piece kind; <see cref="CarpetPainter"/> paints them.
    /// A piece is made by cloning the vanilla straw rug and swapping in our model, collider and
    /// snap points, so health, comfort, burning, sounds and effects behave exactly like a vanilla
    /// rug. Pieces go to their own "Carpets" hammer tab.
    /// </summary>
    [BepInPlugin(PluginGuid, PluginName, PluginVersion)]
    [BepInDependency(Jotunn.Main.ModGuid)]
    [NetworkCompatibility(CompatibilityLevel.EveryoneMustHaveMod, VersionStrictness.Minor)]
    internal class CarpetsPlugin : BaseUnityPlugin
    {
        public const string PluginGuid = "modularcarpets.valheim";
        public const string PluginName = "Modular Carpets";
        public const string PluginVersion = "0.6.0";

        private const string BundleResource = "carpets";
        private const string PalettesResource = "palettes.txt";
        private const string TemplatePrefab = "rug_straw";
        private const string Category = "Carpets";
        private const string ColourButton = "ModularCarpets_Colour";

        private sealed class Variant
        {
            public readonly string Asset;    // mesh prefab in the bundle
            public readonly string Kind;     // mask kind, see KINDS in make_carpets.py
            public readonly string Label;
            public readonly int Scraps;      // base recipe: leather scraps

            public Variant(string asset, string kind, string label, int scraps)
            {
                Asset = asset;
                Kind = kind;
                Label = label;
                Scraps = scraps;
            }
        }

        // Order = order in the hammer tab, per pattern.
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

        // Patterns in hammer order; any others found in the bundle follow alphabetically.
        private static readonly string[] PatternOrder = { "jute", "twill", "tartan", "crosses", "kilim", "jarl" };

        private AssetBundle _bundle;
        private ConfigEntry<KeyboardShortcut> _colourKey;
        private ButtonConfig _colourButton;

        private void Awake()
        {
            _bundle = LoadEmbeddedBundle(BundleResource);
            if (_bundle == null)
            {
                Logger.LogError($"Embedded AssetBundle '{BundleResource}' not found");
                return;
            }
            _colourKey = Config.Bind("Controls", "Change carpet colour", new KeyboardShortcut(KeyCode.G),
                "While placing a carpet: switch to the next colour you have unlocked.");
            _colourButton = new ButtonConfig { Name = ColourButton, ShortcutConfig = _colourKey, ActiveInCustomGUI = false };
            InputManager.Instance.AddButton(PluginGuid, _colourButton);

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
            CarpetPainter.Init(_bundle.LoadAllAssets<Texture2D>(),
                template.GetComponentInChildren<MeshRenderer>(true).sharedMaterial,
                ReadEmbeddedText(PalettesResource));

            var patterns = CarpetPainter.Patterns
                .OrderBy(p => System.Array.IndexOf(PatternOrder, p) < 0 ? int.MaxValue : System.Array.IndexOf(PatternOrder, p))
                .ThenBy(p => p).ToList();
            int count = 0;
            foreach (string pattern in patterns)
            {
                foreach (Variant variant in Variants)
                {
                    if (!CarpetPainter.HasMask(pattern, variant.Kind))
                    {
                        Logger.LogWarning($"Pattern '{pattern}' has no '{variant.Kind}' mask; skipping {variant.Label}");
                        continue;
                    }
                    if (AddPiece(template, variant, pattern))
                        count++;
                }
            }
            Logger.LogInfo($"Registered {count} carpet pieces: {patterns.Count} pattern(s) in {CarpetPainter.Palettes.Count} colours");
        }

        private bool AddPiece(GameObject template, Variant variant, string pattern)
        {
            var source = _bundle.LoadAsset<GameObject>(variant.Asset);
            if (source == null)
            {
                Logger.LogError($"Prefab '{variant.Asset}' missing from bundle");
                return false;
            }

            // Prefab names are saved in worlds: renaming one makes placed pieces vanish.
            GameObject prefab = PrefabManager.Instance.CreateClonedPrefab($"{variant.Asset}_{variant.Kind}_{pattern}", template);

            // Replace the straw rug's model and collider with ours.
            foreach (Transform child in prefab.transform.Cast<Transform>().ToList())
                DestroyImmediate(child.gameObject);
            foreach (Transform child in source.transform)
            {
                GameObject copy = Instantiate(child.gameObject, prefab.transform, false);
                copy.name = child.name;
            }

            var renderer = prefab.transform.Find("model").GetComponent<MeshRenderer>();
            renderer.sharedMaterial = CarpetPainter.Get(pattern, variant.Kind, 0);

            // The vanilla rug's LODGroup pointed at the renderer we just removed.
            LODGroup lod = prefab.GetComponent<LODGroup>();
            if (lod != null)
                lod.SetLODs(new[] { new LOD(0.02f, new Renderer[] { renderer }) });

            var colour = prefab.AddComponent<CarpetColour>();
            colour.Pattern = pattern;
            colour.Kind = variant.Kind;
            colour.Scraps = variant.Scraps;

            var config = new PieceConfig
            {
                Name = $"{Title(pattern)} {variant.Label}",
                Description = Describe(pattern, variant.Label, 0),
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

        private string Describe(string pattern, string label, int colour) =>
            $"A {pattern.Replace('_', ' ')} {label}.\nColour: {CarpetPainter.Palettes[colour].Label} " +
            $"(<color=yellow>{_colourKey.Value}</color> to change)";

        // While building: the colour key, and keeping the selected piece (its recipe and
        // description, which the hammer shows and charges) and the ghost in the chosen colour.
        private void Update()
        {
            Player player = Player.m_localPlayer;
            if (player == null || !player.InPlaceMode() || CarpetPainter.Palettes.Count == 0)
                return;
            Piece selected = player.GetSelectedPiece();
            CarpetColour prefab = selected != null ? selected.GetComponent<CarpetColour>() : null;
            if (prefab == null)
                return;

            if (!CarpetColour.Unlocked(player, CarpetColour.Selected))
                CarpetColour.Selected = 0;      // e.g. another character or world
            bool typing = (Chat.instance != null && Chat.instance.HasFocus()) || Console.IsVisible() || Menu.IsVisible();
            if (!typing && ZInput.GetButtonDown(ColourButton))
            {
                CarpetColour.Selected = NextUnlocked(player, CarpetColour.Selected);
                Palette palette = CarpetPainter.Palettes[CarpetColour.Selected];
                MessageHud.instance?.ShowMessage(MessageHud.MessageType.Center, $"Carpet colour: {palette.Label}");
            }

            if (prefab.Applied != CarpetColour.Selected)
            {
                prefab.Apply(CarpetColour.Selected);
                Variant variant = Variants.FirstOrDefault(v => v.Kind == prefab.Kind && selected.name.StartsWith(v.Asset + "_"));
                selected.m_description = Describe(prefab.Pattern, variant?.Label ?? "carpet", CarpetColour.Selected);
            }
            CarpetColour ghost = StairSnapPatch.Ghost(player)?.GetComponent<CarpetColour>();
            if (ghost != null && ghost.Applied != CarpetColour.Selected)
                ghost.Apply(CarpetColour.Selected);
        }

        private static int NextUnlocked(Player player, int current)
        {
            int n = CarpetPainter.Palettes.Count;
            for (int step = 1; step <= n; step++)
            {
                int next = (current + step) % n;
                if (CarpetColour.Unlocked(player, next))
                    return next;
            }
            return 0;
        }

        // Load from a byte copy, not from the resource stream: a chunk-compressed bundle reads its
        // stream lazily, and a stream that is already closed crashed Unity (bogus allocation size).
        private static AssetBundle LoadEmbeddedBundle(string resourceName)
        {
            byte[] bytes = ReadEmbedded(resourceName);
            return bytes == null ? null : AssetBundle.LoadFromMemory(bytes);
        }

        private static string ReadEmbeddedText(string resourceName) =>
            System.Text.Encoding.UTF8.GetString(ReadEmbedded(resourceName) ?? new byte[0]);

        private static byte[] ReadEmbedded(string resourceName)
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
                return bytes;
            }
        }

        private static string Title(string pattern) =>
            CultureInfo.InvariantCulture.TextInfo.ToTitleCase(pattern.Replace('_', ' '));
    }
}
