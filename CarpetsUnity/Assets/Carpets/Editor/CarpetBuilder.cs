using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEngine;

namespace Carpets.Editor
{
    /// <summary>
    /// Builds one prefab per carpet shape from the Blender FBX files and packs them,
    /// together with every texture in Assets/Carpets/Textures, into the "carpets" AssetBundle.
    ///
    /// The prefabs only hold the parts that are ours (model, collider, snap points). The mod
    /// clones the vanilla rug piece at runtime and moves these parts into the clone, so Piece,
    /// WearNTear, ZNetView, sounds and effects all come from Valheim itself.
    ///
    /// Menu: Carpets > Build AssetBundle
    /// Batch: Unity.exe -batchmode -quit -projectPath CarpetsUnity -executeMethod Carpets.Editor.CarpetBuilder.Build
    /// </summary>
    public static class CarpetBuilder
    {
        private const string Root = "Assets/Carpets";
        private const string PrefabDir = Root + "/Prefabs";
        private const string BundleName = "carpets";
        private const string OutputDir = "AssetBundles";

        private sealed class ShapeDef
        {
            public string Name;
            public bool MeshCollider;   // false: thin box collider like vanilla rugs
        }

        private static readonly ShapeDef[] Shapes =
        {
            new ShapeDef { Name = "Carpet_Floor_2x2", MeshCollider = false },
            new ShapeDef { Name = "Carpet_Stair", MeshCollider = true },
        };

        [MenuItem("Carpets/Build AssetBundle")]
        public static void Build()
        {
            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
            Directory.CreateDirectory(PrefabDir);

            int pieceLayer = RequireLayer("piece");
            int nonSolidLayer = RequireLayer("piece_nonsolid");
            if (!UnityEditorInternal.InternalEditorUtility.tags.Contains("snappoint"))
                throw new Exception("Tag 'snappoint' missing: copy Valheim's TagManager.asset into ProjectSettings.");

            Material placeholder = GetPlaceholderMaterial();
            var assets = new List<string>();
            foreach (ShapeDef shape in Shapes)
                assets.Add(BuildPrefab(shape, placeholder, pieceLayer, nonSolidLayer));

            string[] textures = AssetDatabase.FindAssets("t:Texture2D", new[] { Root + "/Textures" })
                .Select(AssetDatabase.GUIDToAssetPath).ToArray();
            assets.AddRange(textures);
            Debug.Log($"[Carpets] textures: {string.Join(", ", textures.Select(Path.GetFileNameWithoutExtension))}");

            Directory.CreateDirectory(OutputDir);
            var build = new AssetBundleBuild { assetBundleName = BundleName, assetNames = assets.ToArray() };
            AssetBundleManifest manifest = BuildPipeline.BuildAssetBundles(
                OutputDir, new[] { build }, BuildAssetBundleOptions.ChunkBasedCompression, BuildTarget.StandaloneWindows64);
            if (manifest == null)
                throw new Exception("AssetBundle build failed");

            var info = new FileInfo(Path.Combine(OutputDir, BundleName));
            Debug.Log($"[Carpets] bundle written: {info.FullName} ({info.Length / 1024} KiB, {assets.Count} assets)");
        }

        private static string BuildPrefab(ShapeDef shape, Material material, int pieceLayer, int nonSolidLayer)
        {
            string modelPath = $"{Root}/Models/{shape.Name}.fbx";
            var model = AssetDatabase.LoadAssetAtPath<GameObject>(modelPath)
                        ?? throw new Exception($"Missing model {modelPath}");
            MeshFilter source = model.GetComponentsInChildren<MeshFilter>(true).Single();
            Mesh mesh = source.sharedMesh;
            Transform meshTf = source.transform;

            var root = new GameObject(shape.Name) { layer = pieceLayer };

            var visual = new GameObject("model");
            visual.transform.SetParent(root.transform, false);
            visual.AddComponent<MeshFilter>().sharedMesh = mesh;
            visual.AddComponent<MeshRenderer>().sharedMaterial = material;
            ApplyLocalTransform(visual.transform, root.transform, meshTf, model.transform);

            var collider = new GameObject("collider") { layer = nonSolidLayer };
            collider.transform.SetParent(root.transform, false);
            ApplyLocalTransform(collider.transform, root.transform, meshTf, model.transform);
            if (shape.MeshCollider)
            {
                collider.AddComponent<MeshCollider>().sharedMesh = mesh;
            }
            else
            {
                Bounds b = mesh.bounds;
                var box = collider.AddComponent<BoxCollider>();
                box.center = new Vector3(b.center.x, 0.025f, b.center.z);
                box.size = new Vector3(b.size.x, 0.05f, b.size.z);
            }

            int snaps = 0;
            foreach (Transform t in model.GetComponentsInChildren<Transform>(true))
            {
                if (!t.name.StartsWith("snappoint", StringComparison.Ordinal))
                    continue;
                var snap = new GameObject(t.name) { layer = pieceLayer, tag = "snappoint" };
                snap.transform.SetParent(root.transform, false);
                snap.transform.localPosition = model.transform.InverseTransformPoint(t.position);
                snap.SetActive(false);   // vanilla snap points are inactive
                snaps++;
            }

            string path = $"{PrefabDir}/{shape.Name}.prefab";
            PrefabUtility.SaveAsPrefabAsset(root, path);
            UnityEngine.Object.DestroyImmediate(root);

            Bounds mb = mesh.bounds;
            Debug.Log($"[Carpets] {shape.Name}: {mesh.vertexCount} verts, mesh bounds min {Fmt(mb.min)} max {Fmt(mb.max)}, " +
                      $"mesh node pos {Fmt(meshTf.localPosition)} rot {Fmt(meshTf.localEulerAngles)} scale {Fmt(meshTf.localScale)}, " +
                      $"{snaps} snap points");
            return path;
        }

        // Places a prefab child exactly where the FBX mesh node sits relative to the FBX root.
        private static void ApplyLocalTransform(Transform target, Transform parent, Transform meshNode, Transform modelRoot)
        {
            target.localPosition = modelRoot.InverseTransformPoint(meshNode.position);
            target.localRotation = Quaternion.Inverse(modelRoot.rotation) * meshNode.rotation;
            target.localScale = meshNode.lossyScale;
        }

        private static Material GetPlaceholderMaterial()
        {
            const string path = Root + "/Materials/CarpetPlaceholder.mat";
            var mat = AssetDatabase.LoadAssetAtPath<Material>(path);
            if (mat == null)
            {
                mat = new Material(Shader.Find("Standard"));
                AssetDatabase.CreateAsset(mat, path);
            }
            mat.mainTexture = AssetDatabase.LoadAssetAtPath<Texture2D>(Root + "/Textures/carpet_placeholder.png");
            EditorUtility.SetDirty(mat);
            AssetDatabase.SaveAssets();
            return mat;
        }

        private static int RequireLayer(string name)
        {
            int layer = LayerMask.NameToLayer(name);
            if (layer < 0)
                throw new Exception($"Layer '{name}' missing: copy Valheim's TagManager.asset into ProjectSettings.");
            return layer;
        }

        private static string Fmt(Vector3 v) => $"({v.x:0.###}, {v.y:0.###}, {v.z:0.###})";
    }

    /// <summary>Import settings for everything under Assets/Carpets.</summary>
    public class CarpetAssetImport : AssetPostprocessor
    {
        private void OnPreprocessModel()
        {
            if (!assetPath.StartsWith("Assets/Carpets/Models/", StringComparison.Ordinal))
                return;
            var importer = (ModelImporter)assetImporter;
            importer.globalScale = 1f;
            importer.useFileScale = true;
            importer.bakeAxisConversion = false;
            importer.importNormals = ModelImporterNormals.Import;
            importer.importTangents = ModelImporterTangents.CalculateMikk;
            importer.materialImportMode = ModelImporterMaterialImportMode.None;
            importer.importCameras = false;
            importer.importLights = false;
            importer.importAnimation = false;
            importer.animationType = ModelImporterAnimationType.None;
            importer.isReadable = true;   // the stair uses its mesh as a MeshCollider
        }

        private void OnPreprocessTexture()
        {
            if (!assetPath.StartsWith("Assets/Carpets/Textures/", StringComparison.Ordinal))
                return;
            var importer = (TextureImporter)assetImporter;
            bool normal = Path.GetFileNameWithoutExtension(assetPath).EndsWith("_normal", StringComparison.Ordinal);
            importer.textureType = normal ? TextureImporterType.NormalMap : TextureImporterType.Default;
            importer.wrapModeU = TextureWrapMode.Clamp;    // side borders stay at the edges
            importer.wrapModeV = TextureWrapMode.Repeat;   // pattern repeats along the carpet
            importer.mipmapEnabled = true;
            importer.anisoLevel = 4;
            importer.textureCompression = TextureImporterCompression.CompressedHQ;
        }
    }
}
