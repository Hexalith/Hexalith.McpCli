namespace Hexalith.McpCli.Core.Settings;

/// <summary>Forwards writes up to an inclusive byte limit and suppresses further writes or flushes once exceeded.</summary>
internal sealed class BoundedWriteStream(Stream inner, long maxBytes) : Stream
{
    private long _written;

    /// <summary>Gets a value indicating whether a write would have exceeded the inclusive byte limit.</summary>
    internal bool Exceeded { get; private set; }

    /// <inheritdoc />
    public override bool CanRead => false;

    /// <inheritdoc />
    public override bool CanSeek => false;

    /// <inheritdoc />
    public override bool CanWrite => true;

    /// <inheritdoc />
    public override long Length => _written;

    /// <inheritdoc />
    public override long Position
    {
        get => _written;
        set => throw new NotSupportedException();
    }

    /// <inheritdoc />
    public override void Flush()
    {
        if (!Exceeded)
        {
            inner.Flush();
        }
    }

    /// <inheritdoc />
    public override int Read(byte[] buffer, int offset, int count)
        => throw new NotSupportedException();

    /// <inheritdoc />
    public override long Seek(long offset, SeekOrigin origin)
        => throw new NotSupportedException();

    /// <inheritdoc />
    public override void SetLength(long value)
        => throw new NotSupportedException();

    /// <inheritdoc />
    public override void Write(byte[] buffer, int offset, int count)
    {
        ValidateBufferArguments(buffer, offset, count);
        Write(buffer.AsSpan(offset, count));
    }

    /// <inheritdoc />
    public override void Write(ReadOnlySpan<byte> buffer)
    {
        if (buffer.IsEmpty || Exceeded)
        {
            return;
        }

        if (buffer.Length > maxBytes - _written)
        {
            Exceeded = true;
            return;
        }

        inner.Write(buffer);
        _written += buffer.Length;
    }

    /// <inheritdoc />
    public override void WriteByte(byte value)
    {
        ReadOnlySpan<byte> single = [value];
        Write(single);
    }
}
