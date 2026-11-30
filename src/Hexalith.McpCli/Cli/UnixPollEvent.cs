using System.Runtime.InteropServices;

namespace Hexalith.McpCli.Cli;

/// <summary>The descriptor and events exchanged with the .NET Unix poll shim.</summary>
[StructLayout(LayoutKind.Sequential)]
internal struct UnixPollEvent(int fileDescriptor, short events)
{
    /// <summary>The file descriptor to check.</summary>
    internal readonly int FileDescriptor = fileDescriptor;

    /// <summary>The requested event flags.</summary>
    internal readonly short Events = events;

    /// <summary>The event flags reported by the operating system.</summary>
    internal short TriggeredEvents = 0;
}
