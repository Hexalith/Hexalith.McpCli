namespace Hexalith.McpCli.Core.Tests;

/// <summary>Records written bytes and flush calls for bounded-stream assertions.</summary>
internal sealed class TrackingWriteStream : MemoryStream
{
    /// <summary>Gets the number of times <see cref="Flush"/> was invoked.</summary>
    internal int FlushCount { get; private set; }

    /// <inheritdoc />
    public override void Flush()
    {
        FlushCount++;
        base.Flush();
    }
}
