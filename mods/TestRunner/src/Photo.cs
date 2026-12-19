using UnityEngine;

namespace TestRunner
{
    /// Takes a picture from any place without moving the player. A lamp makes dark rooms readable.
    public static class Photo
    {
        public static void Take(string path, Vector3 from, Vector3 target, int width = 1280, int height = 720)
        {
            var holder = new GameObject("TestRunnerCamera");
            RenderTexture texture = RenderTexture.GetTemporary(width, height, 24);
            RenderTexture before = RenderTexture.active;
            Texture2D image = null;
            try
            {
                Camera camera = holder.AddComponent<Camera>();
                camera.CopyFrom(Il2Cpp.GameManager.GetMainCamera());
                camera.enabled = false;
                camera.fieldOfView = 60f;
                camera.nearClipPlane = 0.05f;
                camera.targetTexture = texture;
                holder.transform.position = from;
                holder.transform.LookAt(target);

                Light lamp = holder.AddComponent<Light>();
                lamp.type = LightType.Point;
                lamp.range = 8f;
                lamp.intensity = 1.5f;

                camera.Render();
                RenderTexture.active = texture;
                image = new Texture2D(width, height, TextureFormat.RGB24, false);
                image.ReadPixels(new Rect(0f, 0f, width, height), 0, 0);
                image.Apply();
                File.WriteAllBytes(path, ImageConversion.EncodeToPNG(image));
            }
            finally
            {
                RenderTexture.active = before;
                RenderTexture.ReleaseTemporary(texture);
                if (image != null) UnityEngine.Object.Destroy(image);
                UnityEngine.Object.Destroy(holder);
            }
        }
    }
}
