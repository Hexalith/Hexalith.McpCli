using System.Security.Cryptography;
using System.Reflection;
using System.Text.Json;

using Aspire.Hosting;
using Aspire.Hosting.ApplicationModel;

using Hexalith.EventStore.Aspire;
using Hexalith.McpCli.AppHost;

namespace Hexalith.McpCli.Manifest.Tests;

/// <summary>Keeps SDK owner preparation off the sealed native launch resource.</summary>
public sealed class NativeCatalogRuntimeTests : IDisposable
{
    private readonly string _root = Path.Combine(PhysicalPath(new DirectoryInfo(Path.GetTempPath())),
        "mcpcli-catalog-prep-" + Guid.NewGuid().ToString("N"));

    /// <summary>Creates one inert project file used as both launched and preparation identities.</summary>
    public NativeCatalogRuntimeTests()
    {
        Directory.CreateDirectory(_root);
        File.WriteAllText(ProjectPath,
            "<Project Sdk=\"Microsoft.NET.Sdk\"><PropertyGroup><TargetFramework>net11.0</TargetFramework>"
            + "<EnableDefaultItems>false</EnableDefaultItems></PropertyGroup></Project>");
    }

    private string ProjectPath => Path.Combine(_root, "Hexalith.Tenants.csproj");

    // The operating system can supply a temporary path through a linked ancestor.
    private static string PhysicalPath(DirectoryInfo directory)
    {
        if (directory.Parent is not { } parent) return directory.FullName;
        string path = Path.Combine(PhysicalPath(parent), directory.Name);
        return Directory.ResolveLinkTarget(path, returnFinalTarget: true)?.FullName ?? path;
    }

    /// <summary>A suppressed or argument-overridden launch cannot be the resource passed to PrepareAsync.</summary>
    [Theory]
    [InlineData("suppressed")]
    [InlineData("launch-override")]
    [InlineData("ordinary")]
    public void PreparationSourceUsesBuildCapableCloneOnlyWhenLaunchIsBlocked(string kind)
    {
        IDistributedApplicationBuilder builder = DistributedApplication.CreateBuilder(
            new DistributedApplicationOptions { DisableDashboard = true });
#pragma warning disable ASPIREPROJECTS001
        IResourceBuilder<ProjectResource> launched = builder.AddResource(new ProjectResource("tenants"))
            .WithAnnotation(new SelectedMetadata(ProjectPath, kind == "suppressed"))
            .WithProjectDefaults(new ProjectResourceOptions { ExcludeLaunchProfile = true });
#pragma warning restore ASPIREPROJECTS001
        if (kind == "launch-override") launched.WithAnnotation(new LaunchToolArgsCallbackAnnotation());
        IResourceBuilder<ProjectResource> source = NativeCatalogRuntime.PreparationSource(builder, launched);
        if (kind == "ordinary")
        {
            Assert.Same(launched.Resource, source.Resource);
            Assert.False(NativeCatalogRuntime.PreparationBlocked(launched.Resource));
            return;
        }
        Assert.NotSame(launched.Resource, source.Resource);
        Assert.Equal("tenants-catalog-source", source.Resource.Name);
        Assert.False(source.Resource.GetProjectMetadata().SuppressBuild);
        Assert.Equal(Path.GetFullPath(ProjectPath), Path.GetFullPath(source.Resource.GetProjectMetadata().ProjectPath));
        Assert.Contains(source.Resource.Annotations, annotation => annotation is ExplicitStartupAnnotation);
        Assert.True(NativeCatalogRuntime.PreparationBlocked(launched.Resource));
        Assert.False(NativeCatalogRuntime.PreparationBlocked(source.Resource));
    }

    /// <summary>Catalog composition must keep the launched receiver even when preparation used a clone.</summary>
    [Fact]
    public void BindOwnerKeepsLaunchedReceiverWhenPreparationUsedAClone()
    {
        IDistributedApplicationBuilder builder = DistributedApplication.CreateBuilder(
            new DistributedApplicationOptions { DisableDashboard = true });
#pragma warning disable ASPIREPROJECTS001
        IResourceBuilder<ProjectResource> launched = builder.AddResource(new ProjectResource("tenants"))
            .WithAnnotation(new SelectedMetadata(ProjectPath, true))
            .WithProjectDefaults(new ProjectResourceOptions { ExcludeLaunchProfile = true });
#pragma warning restore ASPIREPROJECTS001
        IResourceBuilder<ProjectResource> source = NativeCatalogRuntime.PreparationSource(builder, launched);
        var prepared = new DevelopmentRouteCatalogOwner(source, typeof(NativeCatalogRuntimeTests).Assembly,
            typeof(NativeCatalogRuntime).Assembly);
        DevelopmentRouteCatalogOwner bound = NativeCatalogRuntime.BindOwner(prepared, launched);
        Assert.Same(launched, bound.Project);
        Assert.Same(prepared.Contracts, bound.Contracts);
        Assert.Same(prepared.Adapters, bound.Adapters);
        var alreadyBound = new DevelopmentRouteCatalogOwner(launched, prepared.Contracts, prepared.Adapters);
        Assert.Same(alreadyBound, NativeCatalogRuntime.BindOwner(alreadyBound, launched));
    }

    /// <summary>The offline preparation path is selected only when both bundle settings are absent.</summary>
    [Theory]
    [InlineData(null, null)]
    [InlineData("/provided", null)]
    [InlineData(null, "provided")]
    [InlineData("", "")]
    public void PartialBundleConfigurationRefusesFallback(string? path, string? digest)
    {
        if (path is null && digest is null)
        {
            Assert.Null(NativeCatalogBundle.LoadConfigured(null!, null!, null, path, digest));
            return;
        }

        IDistributedApplicationBuilder builder = DistributedApplication.CreateBuilder(
            new DistributedApplicationOptions { DisableDashboard = true });
        IResourceBuilder<ProjectResource> project = builder.AddResource(new ProjectResource("projects"));
        InvalidDataException error = Assert.Throws<InvalidDataException>(() =>
            NativeCatalogBundle.LoadConfigured(null!, null!, project, path, digest));
        Assert.Contains("requires both path and SHA-256 settings", error.Message);
    }

    /// <summary>The sealed bundle authenticates every file and refuses unapproved entries before any code loads.</summary>
    [Theory]
    [InlineData("intact", null)]
    [InlineData("missing-manifest", "manifest is missing or linked")]
    [InlineData("manifest-hash", "manifest SHA-256 differs")]
    [InlineData("empty-manifest", "manifest is empty or not a regular file")]
    [InlineData("empty-file", "file 'tenants/owner.dll' is empty or not a regular file")]
    [InlineData("configured-file-hash", "file 'tenants/owner.dll' SHA-256 differs")]
    [InlineData("file-hash", "file 'tenants/owner.dll' SHA-256 differs")]
    [InlineData("extra-file", "contains an extra file")]
    [InlineData("missing-file", "missing files from its manifest")]
    [InlineData("empty-directory", "contains an unsealed empty directory")]
    [InlineData("linked-file", "contains a symbolic link")]
    [InlineData("linked-directory", "contains a symbolic link")]
    public void BundleVerificationRequiresExactRegularFiles(string change, string? message)
    {
        string bundle = Path.Combine(_root, "bundle");
        Directory.CreateDirectory(bundle);
        var files = new Dictionary<string, string>();
        foreach (string name in new[] { "tenants/owner.dll", "parties/owner.dll", "projects/owner.dll", "evidence.json" })
        {
            string path = Path.Combine(bundle, name);
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            if (change == "empty-file" && name == "tenants/owner.dll")
                File.WriteAllBytes(path, []);
            else
                File.WriteAllText(path, name);
            files.Add(name, Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(path))));
        }
        string manifest = Path.Combine(bundle, "manifest.json");
        File.WriteAllBytes(manifest, JsonSerializer.SerializeToUtf8Bytes(new { schemaVersion = 1, files }));
        string digest = NativeCatalogBundle.Digest(manifest);
        string tenant = Path.Combine(bundle, "tenants", "owner.dll");
        if (change == "missing-manifest") File.Delete(manifest);
        if (change == "manifest-hash") File.AppendAllText(manifest, " ");
        if (change == "empty-manifest")
        {
            File.WriteAllBytes(manifest, []);
            digest = Convert.ToHexStringLower(SHA256.HashData([]));
        }
        if (change is "file-hash" or "configured-file-hash") File.AppendAllText(tenant, "tampered");
        if (change == "extra-file") File.WriteAllText(Path.Combine(bundle, "unexpected"), "extra");
        if (change == "missing-file") Directory.Delete(Path.Combine(bundle, "tenants"), recursive: true);
        if (change == "empty-directory") Directory.CreateDirectory(Path.Combine(bundle, "extra"));
        if (change == "linked-file") File.CreateSymbolicLink(Path.Combine(bundle, "linked"), tenant);
        if (change == "linked-directory") Directory.CreateSymbolicLink(Path.Combine(bundle, "linked"), Path.GetDirectoryName(tenant)!);

        if (change == "configured-file-hash")
        {
            IDistributedApplicationBuilder builder = DistributedApplication.CreateBuilder(
                new DistributedApplicationOptions { DisableDashboard = true });
            var tenants = builder.AddResource(new ProjectResource("tenants"));
            var parties = builder.AddResource(new ProjectResource("parties"));
            var projects = builder.AddResource(new ProjectResource("projects"));
            InvalidDataException error = Assert.Throws<InvalidDataException>(() =>
                NativeCatalogBundle.LoadConfigured(tenants, parties, projects, bundle, digest));
            Assert.Contains(message!, error.Message);
        }
        else if (message is null) Assert.Equal(digest, NativeCatalogBundle.Verify(bundle, digest));
        else Assert.Contains(message, Assert.Throws<InvalidDataException>(() => NativeCatalogBundle.Verify(bundle, digest)).Message);
    }

    /// <summary>Even a correctly hashed DLL cannot substitute for byte-identical SDK images.</summary>
    [Fact]
    public void BundleLoaderChecksActualSharedSdkBytes()
    {
        string sdk = typeof(DevelopmentRouteCatalogOwner).Assembly.Location;
        string copy = Path.Combine(_root, Path.GetFileName(sdk));
        File.Copy(sdk, copy);
        var context = new NativeCatalogBundleLoadContext(_root, requireJsonContracts: false);
        try
        {
            Assert.True(context.IsCollectible);
            context.VerifySharedSdk();
            Assembly shared = typeof(DevelopmentRouteCatalogOwner).Assembly;
            Assert.Same(shared, context.LoadArtifact(shared.GetName().Name!));
            using (FileStream tamper = File.Open(copy, FileMode.Append))
                tamper.WriteByte(0x2a);
            Assert.Equal(shared.FullName, AssemblyName.GetAssemblyName(copy).FullName);
            Assert.Contains("differs from the actual AppHost SDK", Assert.Throws<InvalidDataException>(context.VerifySharedSdk).Message);
        }
        finally
        {
            context.Unload();
        }
    }

    /// <inheritdoc />
    public void Dispose() => Directory.Delete(_root, recursive: true);

    private sealed class SelectedMetadata(string path, bool suppressBuild) : IProjectMetadata
    {
        public string ProjectPath { get; } = path;
        public bool SuppressBuild { get; } = suppressBuild;
    }

    private sealed class LaunchToolArgsCallbackAnnotation : IResourceAnnotation;
}
