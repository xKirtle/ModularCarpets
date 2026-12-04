using System.Collections.Generic;
using HarmonyLib;
using UnityEngine;

namespace Carpets
{
    /// <summary>
    /// The colour of one carpet. Lives on every carpet prefab, so on placed pieces, the placement
    /// ghost and the hammer's prefab alike.
    ///
    /// The player picks a colour (<see cref="Selected"/>) while building. A newly placed carpet
    /// stores it in its ZDO, so it is saved with the world and synced to other players; anything
    /// else (ghost, prefab, icon renders) shows the selected colour. Applying a colour sets the
    /// material and the piece's recipe: the base cost plus a little of the colour's material,
    /// which is also what deconstructing it refunds.
    /// </summary>
    internal sealed class CarpetColour : MonoBehaviour
    {
        // Serialized so they survive Instantiate (Unity copies public fields of runtime-added components).
        public string Pattern;
        public string Kind;
        public int Scraps;

        /// <summary>Colour (palette index) chosen by the local player.</summary>
        public static int Selected;

        /// <summary>Set while Player.PlacePiece runs: the colour a newly created carpet should take.</summary>
        internal static int Placing = -1;

        private static readonly int ColourKey = "modularcarpets_colour".GetStableHashCode();
        private const string BaseItem = "LeatherScraps";
        private static readonly Dictionary<string, ItemDrop> Items = new Dictionary<string, ItemDrop>();

        public int Applied { get; private set; } = -1;
        private int _placing = -1;

        private void Awake()
        {
            _placing = Placing;
            Apply(Selected);    // ghost / icon / preview; placed pieces re-apply from their ZDO in Start
        }

        private void Start()
        {
            ZDO zdo = GetComponent<ZNetView>()?.GetZDO();
            if (zdo == null)
                return;
            if (_placing >= 0 && zdo.IsOwner() && zdo.GetInt(ColourKey, -1) < 0)
                zdo.Set(ColourKey, _placing);
            Apply(zdo.GetInt(ColourKey, 0));
        }

        public void Apply(int colour)
        {
            colour = Mathf.Clamp(colour, 0, CarpetPainter.Palettes.Count - 1);
            var model = transform.Find("model")?.GetComponent<MeshRenderer>();
            if (model != null)
                model.sharedMaterial = CarpetPainter.Get(Pattern, Kind, colour);
            Requirement(colour, GetComponent<Piece>());
            Applied = colour;
        }

        private void Requirement(int colour, Piece piece)
        {
            if (piece == null || ObjectDB.instance == null)
                return;          // too early: the recipe from the PieceConfig stays until ObjectDB exists
            ItemDrop baseItem = Item(BaseItem);
            if (baseItem == null)
                return;
            var reqs = new List<Piece.Requirement>
            {
                new Piece.Requirement { m_resItem = baseItem, m_amount = Scraps, m_recover = true },
            };
            Palette palette = CarpetPainter.Palettes[colour];
            ItemDrop dye = palette.Item == BaseItem ? null : Item(palette.Item);
            if (dye != null)
                reqs.Add(new Piece.Requirement { m_resItem = dye, m_amount = DyeAmount(Scraps), m_recover = true });
            piece.m_resources = reqs.ToArray();
        }

        /// <summary>1 for 2x2 pieces, 2 for wide pieces and stair runners.</summary>
        public static int DyeAmount(int scraps) => (scraps + 3) / 4;

        public static ItemDrop Item(string prefab)
        {
            if (!Items.TryGetValue(prefab, out ItemDrop item) || item == null)
                Items[prefab] = item = ObjectDB.instance?.GetItemPrefab(prefab)?.GetComponent<ItemDrop>();
            return item;
        }

        /// <summary>Leather is always available; other colours once their material has been found.</summary>
        public static bool Unlocked(Player player, int colour)
        {
            if (colour == 0 || player == null || player.NoCostCheat())
                return true;
            ItemDrop item = Item(CarpetPainter.Palettes[colour].Item);
            return item != null && player.IsMaterialKnown(item.m_itemData.m_shared.m_name);
        }
    }

    /// <summary>Tells carpets created by a placement which colour they were placed in.</summary>
    [HarmonyPatch(typeof(Player), nameof(Player.PlacePiece))]
    internal static class PlaceCarpetPatch
    {
        private static void Prefix(Piece piece) =>
            CarpetColour.Placing = piece != null && piece.GetComponent<CarpetColour>() != null ? CarpetColour.Selected : -1;

        private static void Postfix() => CarpetColour.Placing = -1;
    }
}
