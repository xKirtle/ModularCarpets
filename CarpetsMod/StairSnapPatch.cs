using System.Collections.Generic;
using System.Reflection;
using HarmonyLib;
using UnityEngine;

namespace Carpets
{
    /// <summary>
    /// Makes stair runners lock onto the stair being aimed at.
    ///
    /// Vanilla snapping drops the ghost at the aimed point and then pairs the closest snap points
    /// within a short radius, so aiming near either end of a stair leaves the runner floating.
    /// While a runner ghost is held and the crosshair is on a supported stair, this moves the ghost
    /// to exactly that stair's transform. Placing uses the ghost's transform, so the placed piece
    /// matches. A manually selected snap point, or aiming at anything else, keeps vanilla behaviour.
    /// </summary>
    [HarmonyPatch(typeof(Player), "UpdatePlacementGhost")]
    internal static class StairSnapPatch
    {
        private const string Runner = CarpetsPlugin.PrefabPrefix + "Stair_";

        // Stairs that share the vanilla stone stair profile (8 x 0.125 m rise, 0.25 m run).
        private static readonly HashSet<string> SupportedStairs = new HashSet<string>
        {
            "stone_stair", "piece_grausten_stonestair", "blackmarble_stair",
        };

        private static readonly AccessTools.FieldRef<Player, GameObject> Ghost =
            AccessTools.FieldRefAccess<Player, GameObject>("m_placementGhost");
        private static readonly AccessTools.FieldRef<Player, int> ManualSnapPoint =
            AccessTools.FieldRefAccess<Player, int>("m_manualSnapPoint");
        private static readonly MethodInfo PieceRayTest = AccessTools.Method(typeof(Player), "PieceRayTest");

        private static void Postfix(Player __instance)
        {
            GameObject ghost = Ghost(__instance);
            if (ghost == null || !ghost.activeSelf || ManualSnapPoint(__instance) >= 0)
                return;
            if (!PrefabName(ghost).StartsWith(Runner))
                return;

            Piece stair = AimedStair(__instance);
            if (stair != null)
                ghost.transform.SetPositionAndRotation(stair.transform.position, stair.transform.rotation);
        }

        private static Piece AimedStair(Player player)
        {
            // PieceRayTest(out Vector3 point, out Vector3 normal, out Piece piece,
            //              out Heightmap heightmap, out Collider waterSurface, bool water)
            object[] args = { null, null, null, null, null, false };
            if (PieceRayTest == null || !(bool)PieceRayTest.Invoke(player, args))
                return null;
            var piece = args[2] as Piece;
            return piece != null && SupportedStairs.Contains(PrefabName(piece.gameObject)) ? piece : null;
        }

        private static string PrefabName(GameObject go)
        {
            string name = go.name;
            int clone = name.IndexOf("(Clone)");
            return clone >= 0 ? name.Substring(0, clone).TrimEnd() : name;
        }
    }
}
