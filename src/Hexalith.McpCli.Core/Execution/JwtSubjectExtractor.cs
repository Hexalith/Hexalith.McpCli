using System.Buffers.Text;
using System.Diagnostics.CodeAnalysis;
using System.Globalization;
using System.Text;
using System.Text.Json;
using Hexalith.McpCli.Core.Settings;

namespace Hexalith.McpCli.Core.Execution;

/// <summary>
/// Extracts a single non-empty string <c>sub</c> claim from a compact JWS bearer token without extra dependencies.
/// Signature verification remains the Gateway's responsibility; this helper only derives the actor claim fail-closed.
/// </summary>
public static class JwtSubjectExtractor
{
    private static readonly JsonDocumentOptions ParseOptions = new()
    {
        AllowDuplicateProperties = false,
        MaxDepth = 32,
    };

    private static readonly UTF8Encoding StrictUtf8 = new(encoderShouldEmitUTF8Identifier: false, throwOnInvalidBytes: true);

    /// <summary>Attempts to decode a compact JWS and read a single non-empty string <c>sub</c> claim.</summary>
    /// <param name="token">The acquired bearer token.</param>
    /// <param name="subject">The extracted non-empty <c>sub</c> claim when successful; otherwise <see langword="null" />.</param>
    /// <returns><see langword="true" /> when <paramref name="token" /> is a structurally valid compact JWS with a valid string <c>sub</c>; otherwise <see langword="false" />.</returns>
    public static bool TryExtractSubject(string? token, [NotNullWhen(true)] out string? subject)
    {
        subject = null;
        if (string.IsNullOrEmpty(token) || token.Length > TokenSourceKinds.MaximumTokenLength)
        {
            return false;
        }

        int firstDot = token.IndexOf('.');
        if (firstDot <= 0)
        {
            return false;
        }

        int secondDot = token.IndexOf('.', firstDot + 1);
        if (secondDot <= firstDot + 1 || secondDot >= token.Length - 1)
        {
            return false;
        }

        if (token.IndexOf('.', secondDot + 1) >= 0)
        {
            return false;
        }

        ReadOnlySpan<char> headerSegment = token.AsSpan(0, firstDot);
        ReadOnlySpan<char> payloadSegment = token.AsSpan(firstDot + 1, secondDot - firstDot - 1);
        ReadOnlySpan<char> signatureSegment = token.AsSpan(secondDot + 1);

        if (!IsValidBase64UrlSegment(headerSegment)
            || !IsValidBase64UrlSegment(payloadSegment)
            || !IsValidBase64UrlSegment(signatureSegment))
        {
            return false;
        }

        if (!TryDecodeJsonObject(headerSegment, out byte[]? headerBytes) || !IsValidHeader(headerBytes))
        {
            return false;
        }

        if (!TryDecodeJsonObject(payloadSegment, out byte[]? payloadBytes))
        {
            return false;
        }

        try
        {
            using JsonDocument payload = JsonDocument.Parse(payloadBytes, ParseOptions);
            JsonElement root = payload.RootElement;
            if (root.ValueKind != JsonValueKind.Object
                || !root.TryGetProperty("sub", out JsonElement subElement)
                || subElement.ValueKind != JsonValueKind.String)
            {
                return false;
            }

            string? value = subElement.GetString();
            if (string.IsNullOrWhiteSpace(value) || ContainsForbiddenSubjectCharacter(value))
            {
                return false;
            }

            subject = value;
            return true;
        }
        catch (JsonException)
        {
            return false;
        }
    }

    private static bool ContainsForbiddenSubjectCharacter(string value)
    {
        foreach (Rune rune in value.EnumerateRunes())
        {
            UnicodeCategory category = Rune.GetUnicodeCategory(rune);
            if (category is UnicodeCategory.Control
                or UnicodeCategory.Format
                or UnicodeCategory.LineSeparator
                or UnicodeCategory.ParagraphSeparator)
            {
                return true;
            }
        }

        return false;
    }

    private static bool IsValidBase64UrlSegment(ReadOnlySpan<char> segment)
    {
        if (segment.Length == 0 || segment.Length % 4 == 1)
        {
            return false;
        }

        foreach (char character in segment)
        {
            bool valid = character is (>= 'A' and <= 'Z')
                or (>= 'a' and <= 'z')
                or (>= '0' and <= '9')
                or '-'
                or '_';
            if (!valid)
            {
                return false;
            }
        }

        return true;
    }

    private static bool TryDecodeJsonObject(ReadOnlySpan<char> segment, [NotNullWhen(true)] out byte[]? decoded)
    {
        decoded = null;
        try
        {
            byte[] bytes = Base64Url.DecodeFromChars(segment);
            if (bytes.Length >= 3 && bytes[0] == 0xEF && bytes[1] == 0xBB && bytes[2] == 0xBF)
            {
                return false;
            }

            _ = StrictUtf8.GetString(bytes);
            decoded = bytes;
            return true;
        }
        catch (Exception exception) when (exception is FormatException or DecoderFallbackException or ArgumentException)
        {
            return false;
        }
    }

    private static bool IsValidHeader(byte[] headerBytes)
    {
        try
        {
            using JsonDocument header = JsonDocument.Parse(headerBytes, ParseOptions);
            JsonElement root = header.RootElement;
            if (root.ValueKind != JsonValueKind.Object
                || !root.TryGetProperty("alg", out JsonElement algElement)
                || algElement.ValueKind != JsonValueKind.String)
            {
                return false;
            }

            string? alg = algElement.GetString();
            return !string.IsNullOrEmpty(alg)
                && !alg.Any(static character => char.IsWhiteSpace(character) || char.IsControl(character))
                && !string.Equals(alg, "none", StringComparison.OrdinalIgnoreCase);
        }
        catch (JsonException)
        {
            return false;
        }
    }
}
