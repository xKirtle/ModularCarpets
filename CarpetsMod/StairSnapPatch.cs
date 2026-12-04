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
    /// to exactly that stair's transform (the wide runner: centred between the aimed stair and its
    /// side-by-side neighbour). Placing uses the ghost's transform, so the placed piece matches.
    /// A manually selected snap point, or aiming at anything else, keeps vanilla behaviour.
    /// </summary>
    [HarmonyPatch(typeof(Player), "UpdatePlacementGhost")]
    internal static class StairSnapPatch
    {
        private const string NarrowRunner = "Carpet_Stair_";
        private const string WideRunner = "Carpet_Stair_Wide_";
        private const float StairWidth = 2f;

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

        private static readonly List<Piece> Nearby = new List<Piece>();

        private static void Postfix(Player __instance)
        {
            GameObject ghost = Ghost(__instance);
            if (ghost == null || !ghost.activeSelf || ManualSnapPoint(__instance) >= 0)
                return;

            string ghostName = PrefabName(ghost);
            bool wide = ghostName.StartsWith(WideRunner);
            if (!wide && !ghostName.StartsWith(NarrowRunner))
                return;

            Piece stair = AimedStair(__instance, out Vector3 aimPoint);
            if (stair == null)
                return;

            Transform st = stair.transform;
            Vector3 position = st.position;
            if (wide)
            {
                Piece neighbour = SideNeighbour(stair, aimPoint);
                if (neighbour == null)
                    return;   // a lone stair: leave the wide runner to vanilla snapping
                position = (st.position + neighbour.transform.position) * 0.5f;
            }
            ghost.transform.SetPositionAndRotation(position, st.rotation);
        }

        private static Piece AimedStair(Player player, out Vector3 point)
        {
            // PieceRayTest(out Vector3 point, out Vector3 normal, out Piece piece,
            //              out Heightmap heightmap, out Collider waterSurface, bool water)
            object[] args = { null, null, null, null, null, false };
            point = Vector3.zero;
            if (PieceRayTest == null || !(bool)PieceRayTest.Invoke(player, args))
                return null;
            point = (Vector3)args[0];
            var piece = args[2] as Piece;
            return piece != null && SupportedStairs.Contains(PrefabName(piece.gameObject)) ? piece : null;
        }

        /// <summary>The same kind of stair directly beside this one, preferring the aimed side.</summary>
        private static Piece SideNeighbour(Piece stair, Vector3 aimPoint)
        {
            Transform st = stair.transform;
            string kind = PrefabName(stair.gameObject);
            float aimedSide = Mathf.Sign(Vector3.Dot(aimPoint - st.position, st.right));
            if (aimedSide == 0f)
                aimedSide = 1f;

            Nearby.Clear();
            Piece.GetAllPiecesInRadius(st.position, StairWidth + 0.5f, Nearby);
            foreach (float side in new[] { aimedSide, -aimedSide })
            {
                Vector3 expected = st.position + st.right * (StairWidth * side);
                foreach (Piece other in Nearby)
                {
                    if (other == stair || PrefabName(other.gameObject) != kind)
                        continue;
                    if ((other.transform.position - expected).sqrMagnitude < 0.05f * 0.05f &&
                        Quaternion.Angle(other.transform.rotation, st.rotation) < 1f)
                        return other;
                }
            }
            return null;
        }

        private static string PrefabName(GameObject go)
        {
            string name = go.name;
            int clone = name.IndexOf("(Clone)");
            return clone >= 0 ? name.Substring(0, clone).TrimEnd() : name;
        }
    }
}
