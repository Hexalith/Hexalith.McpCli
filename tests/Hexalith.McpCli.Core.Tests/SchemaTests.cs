using System.Text.Json;
using System.Text.Json.Nodes;
using Hexalith.McpCli.Abstractions;
using Hexalith.McpCli.Core.Catalog;
using Hexalith.McpCli.Core.Schema;
using Hexalith.McpCli.Core.Serialization;
using Hexalith.McpCli.Sample.Contracts;
using Json.Schema;
using Shouldly;
using StringContracts = global::Catalog.String.Contracts;

namespace Hexalith.McpCli.Core.Tests;

/// <summary>Verifies canonical schema derivation and shared validation.</summary>
public sealed class SchemaTests
{
    /// <summary>Tests mixed members, nested closure, descriptions, and get-only exclusion.</summary>
    [Fact]
    public void MixedMembersFollowEffectiveJsonMetadata()
    {
        JsonSerializerOptions options = TestOptions();
        DerivedSchema derived = SchemaDeriver.Derive(typeof(MixedCommand), options, IdentifierKind.String, true);
        JsonObject root = (JsonObject)derived.Node;
        JsonObject properties = (JsonObject)root["properties"]!;

        root["type"]!.GetValue<string>().ShouldBe("object");
        root["additionalProperties"]!.GetValue<bool>().ShouldBeFalse();
        properties.ContainsKey("Name").ShouldBeTrue();
        properties.ContainsKey("Derived").ShouldBeFalse();
        properties["Name"]!["description"]!.GetValue<string>().ShouldBe("The constructor-bound name.");
        properties["Nested"]!["properties"]!["Count"]!["description"]!.GetValue<string>().ShouldBe("The count inside a nested value.");
        properties["Nested"]!["additionalProperties"]!.GetValue<bool>().ShouldBeFalse();
        properties["Items"]!["items"]!["additionalProperties"]!.GetValue<bool>().ShouldBeFalse();
        properties["Optional"]!["type"]!.ToJsonString().ShouldContain("null");
        root["required"]!.ToJsonString().ShouldContain("Required");
        root["required"]!.ToJsonString().ShouldContain("Name");
        PayloadValidator.Validate(derived, "{\"Name\":\"x\",\"Nested\":{\"Count\":1},\"Items\":[],\"Required\":\"r\",\"Mode\":1,\"tenant/~\":\"tenant\"}", true).IsValid.ShouldBeTrue();
    }

    /// <summary>Tests an explicit getter-only constructor binding and an ignored computed getter.</summary>
    [Fact]
    public void ConstructorBoundGetterRemainsInput()
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(CtorBoundCommand), TestOptions(), IdentifierKind.String, true);
        JsonObject properties = (JsonObject)schema.Node["properties"]!;
        properties.ContainsKey("Value").ShouldBeTrue();
        properties.ContainsKey("Length").ShouldBeFalse();
        properties["Value"]!["description"]!.GetValue<string>().ShouldBe("The constructor-bound input.");
        PayloadValidator.Validate(schema, "{\"Value\":\"okay\"}", true).IsValid.ShouldBeTrue();
    }

    /// <summary>Tests provider caching and canonical non-converter settings.</summary>
    [Fact]
    public void ProviderIsReadOnceAndOnlyConvertersAreCopied()
    {
        JsonSerializerOptions first = TestOptions();
        JsonSerializerOptions second = TestOptions();
        ReferenceEquals(first, second).ShouldBeTrue();
        FixtureSerializerOptions.ReadCount.ShouldBe(1);
        first.IsReadOnly.ShouldBeTrue();
        first.PropertyNamingPolicy.ShouldBeNull();
        first.PropertyNameCaseInsensitive.ShouldBeFalse();
        first.DefaultIgnoreCondition.ShouldBe(System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull);
        first.UnmappedMemberHandling.ShouldBe(System.Text.Json.Serialization.JsonUnmappedMemberHandling.Disallow);
        first.Converters[0].ShouldBeOfType<SampleItemIdConverter>();
        first.Converters[1].ShouldBeOfType<NumericIdentifierConverter>();
        first.Converters[2].ShouldBeOfType<System.Text.Json.Serialization.JsonNumberEnumConverter<StatusValue>>();
        first.TypeInfoResolver.ShouldNotBeSameAs(FixtureSerializerOptions.Resolver);
        JsonSerializer.Serialize(new { Value = (string?)null }, first).ShouldBe("{}");
        McpCliJson.Result.PropertyNamingPolicy.ShouldBe(JsonNamingPolicy.CamelCase);
        McpCliJson.Result.WriteIndented.ShouldBeTrue();
        JsonSerializer.Serialize(StatusValue.Complete, McpCliJson.Result).ShouldBe("\"complete\"");
        Should.Throw<JsonException>(() => JsonSerializer.Deserialize<MixedCommand>("{\"unknown\":1}", first));
    }

    /// <summary>Tests declaration-only identifier patterns and String minLength for both Module kinds.</summary>
    [Theory]
    [InlineData(IdentifierKind.Ulid, true)]
    [InlineData(IdentifierKind.String, false)]
    public void IdentifiersFollowDeclaredKind(IdentifierKind kind, bool expectPattern)
    {
        DerivedSchema derived = SchemaDeriver.Derive(typeof(IdentifierCommand), TestOptions(), kind, true,
            new Dictionary<PropertyRole, string?> { [PropertyRole.AggregateId] = nameof(IdentifierCommand.ItemKey) });
        JsonObject properties = (JsonObject)derived.Node["properties"]!;
        (properties["ItemKey"]!["pattern"] is not null).ShouldBe(expectPattern);
        properties["ItemKey"]!["type"]!.GetValue<string>().ShouldBe("string");
        properties["ItemKey"]!["minLength"]!.GetValue<int>().ShouldBe(expectPattern ? 26 : 1);
        if (expectPattern)
        {
            properties["ItemKey"]!["maxLength"]!.GetValue<int>().ShouldBe(26);
        }
        else
        {
            properties["ItemKey"]!["maxLength"].ShouldBeNull();
            PayloadValidator.Validate(derived, "{\"ItemKey\":\"\"}", true)
                .Violations.Select(violation => violation.Path).ShouldContain("/ItemKey");
            PayloadValidator.Validate(derived, "{\"ItemKey\":\" \"}", true).IsValid.ShouldBeTrue();
            PayloadValidator.Validate(derived, "{\"ItemKey\":\"item-1\"}", true).IsValid.ShouldBeTrue();
        }

        PayloadValidator.Validate(derived, "{\"ItemKey\":null}", true).Violations.Select(violation => violation.Path).ShouldContain("/ItemKey");
        properties["Tracking"]!["pattern"]!.GetValue<string>().ShouldBe(SchemaDeriver.UlidPattern);
        properties["Tracking"]!["minLength"]!.GetValue<int>().ShouldBe(26);
        properties["Tracking"]!["maxLength"]!.GetValue<int>().ShouldBe(26);
        PayloadValidator.Validate(derived, "{\"ItemKey\":\"01ARZ3NDEKTSV4RRFFQ69G5FAV\",\"Tracking\":\"\"}", true)
            .Violations.Select(violation => violation.Path).ShouldContain("/Tracking");
        properties["ExternalId"]!["type"]!.ToJsonString().ShouldContain("integer");
        properties["ExternalId"]!["pattern"].ShouldBeNull();
        properties["ExternalId"]!["minLength"].ShouldBeNull();
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(InvalidIdentifierCommand), TestOptions(), kind, true))
            .Category.ShouldBe("invalid_identifier_type");
    }

    /// <summary>Explicit required String query members constrain the serialized property and the object root.</summary>
    [Fact]
    public void RequiredStringQueryIdentifierRejectsMissingNullAndBlankValues()
    {
        CatalogSnapshot catalog = CatalogBuilder.Build([typeof(StringContracts.RequiredSubjectQuery).Assembly]);
        catalog.Diagnostics.ShouldBeEmpty();
        OperationDescriptor operation = catalog.Modules.Single().Operations
            .Single(item => item.ContractType == typeof(StringContracts.RequiredSubjectQuery));
        DerivedSchema schema = operation.Schema;

        schema.Node["type"]!.GetValue<string>().ShouldBe("object");
        schema.Node["required"]!.AsArray().Select(member => member!.GetValue<string>()).ShouldBe(["subject"]);
        schema.Node["properties"]!["subject"]!["description"]!.GetValue<string>()
            .ShouldBe("The subject identifier issued by the identity provider.");
        schema.Node["properties"]!["subject"]!["type"]!.GetValue<string>().ShouldBe("string");
        schema.Node["properties"]!["subject"]!["minLength"]!.GetValue<int>().ShouldBe(1);
        schema.Node["properties"]!["subject"]!["pattern"]!.GetValue<string>().ShouldNotBeNullOrWhiteSpace();
        schema.Node["properties"]!["OptionalKey"]!["minLength"]!.GetValue<int>().ShouldBe(1);
        schema.Node["properties"]!["OptionalKey"]!["pattern"].ShouldBeNull();

        foreach (string payload in new[] { "null", "[]", "{}", """{"Subject":"subject-1"}""", """{"subject":null}""" })
        {
            PayloadValidator.Validate(schema, payload, isCommand: false).IsValid.ShouldBeFalse(payload);
        }

        PayloadValidationResult emptySubject = PayloadValidator.Validate(schema, """{"subject":""}""", isCommand: false);
        emptySubject.IsValid.ShouldBeFalse();
        emptySubject.Violations.Where(violation => violation.Path == "/subject").Select(violation => violation.Message)
            .ShouldBe([
                "Value should be at least 1 characters",
                "The string value is not a match for the indicated regular expression",
            ]);

        IEnumerable<string> blanks = Enumerable.Range(0, char.MaxValue + 1)
            .Select(value => (char)value).Where(char.IsWhiteSpace).Select(value => value.ToString()).Prepend(string.Empty);
        foreach (string blank in blanks)
        {
            string payload = JsonSerializer.Serialize(new { subject = blank });
            PayloadValidator.Validate(schema, payload, isCommand: false).Violations
                .ShouldContain(violation => violation.Path == "/subject");
        }

        PayloadValidationResult emptyOptional = PayloadValidator.Validate(schema, """{"subject":" 研究/abc ","OptionalKey":""}""", isCommand: false);
        emptyOptional.IsValid.ShouldBeFalse();
        emptyOptional.Violations.ShouldContain(violation => violation.Path == "/OptionalKey"
            && violation.Message == "Value should be at least 1 characters");
        PayloadValidator.Validate(schema, """{"subject":" 研究/abc ","OptionalKey":" "}""", isCommand: false).IsValid.ShouldBeTrue();
        PayloadValidator.Validate(schema, """{"subject":" 研究/abc ","OptionalKey":"k"}""", isCommand: false).IsValid.ShouldBeTrue();
        PayloadValidator.Validate(schema, """{"subject":"index","OptionalKey":null}""", isCommand: false).IsValid.ShouldBeTrue();
        PayloadValidator.Validate(schema, """{"subject":"index"}""", isCommand: false).IsValid.ShouldBeTrue();
    }

    /// <summary>Optional query roots and envelope-filled identifiers do not opt in.</summary>
    [Fact]
    public void QueryIdentifierRefinementLeavesOptionalAndEnvelopeRequirementsUnchanged()
    {
        DerivedSchema optional = SchemaDeriver.Derive(typeof(StringContracts.ListItemsQuery),
            McpCliJson.Payload, IdentifierKind.String, isCommand: false);
        PayloadValidator.Validate(optional, "null", isCommand: false).IsValid.ShouldBeTrue();

        DerivedSchema nullable = SchemaDeriver.Derive(typeof(NullableRequiredStringQuery),
            McpCliJson.Payload, IdentifierKind.String, isCommand: false);
        nullable.Node["properties"]!["Subject"]!["pattern"].ShouldBeNull();
        nullable.Node["properties"]!["Subject"]!["minLength"]!.GetValue<int>().ShouldBe(1);
        PayloadValidator.Validate(nullable, "null", isCommand: false).IsValid.ShouldBeTrue();
        PayloadValidator.Validate(nullable, """{"Subject":null}""", isCommand: false).IsValid.ShouldBeTrue();
        PayloadValidator.Validate(nullable, "{}", isCommand: false).IsValid.ShouldBeFalse();
        PayloadValidator.Validate(nullable, """{"Subject":""}""", isCommand: false)
            .Violations.ShouldContain(violation => violation.Path == "/Subject");
        PayloadValidator.Validate(nullable, """{"Subject":" "}""", isCommand: false).IsValid.ShouldBeTrue();

        DerivedSchema envelope = SchemaDeriver.Derive(typeof(StringContracts.RequiredSubjectQuery),
            McpCliJson.Payload, IdentifierKind.String, isCommand: false,
            new Dictionary<PropertyRole, string?> { [PropertyRole.Tenant] = nameof(StringContracts.RequiredSubjectQuery.Subject) });
        envelope.Node["properties"]!["subject"]!["readOnly"]!.GetValue<bool>().ShouldBeTrue();
        envelope.Node["properties"]!["subject"]!["pattern"].ShouldBeNull();
        envelope.Node["properties"]!["subject"]!["minLength"].ShouldBeNull();
        envelope.Node["properties"]!["OptionalKey"]!["minLength"]!.GetValue<int>().ShouldBe(1);
        PayloadValidator.Validate(envelope, "null", isCommand: false).IsValid.ShouldBeTrue();

        DerivedSchema command = SchemaDeriver.Derive(typeof(StringContracts.RequiredSubjectQuery),
            McpCliJson.Payload, IdentifierKind.String, isCommand: true);
        command.Node["properties"]!["subject"]!["pattern"].ShouldBeNull();
        command.Node["properties"]!["subject"]!["minLength"]!.GetValue<int>().ShouldBe(1);
        command.Node["properties"]!["OptionalKey"]!["minLength"]!.GetValue<int>().ShouldBe(1);
        PayloadValidator.Validate(command, """{"subject":""}""", isCommand: true)
            .Violations.ShouldContain(violation => violation.Path == "/subject");
        PayloadValidator.Validate(command, """{"subject":" "}""", isCommand: true).IsValid.ShouldBeTrue();

        DerivedSchema ulid = SchemaDeriver.Derive(typeof(StringContracts.RequiredSubjectQuery),
            McpCliJson.Payload, IdentifierKind.Ulid, isCommand: false);
        ulid.Node["properties"]!["subject"]!["pattern"]!.GetValue<string>().ShouldBe(SchemaDeriver.UlidPattern);
        ulid.Node["properties"]!["subject"]!["minLength"]!.GetValue<int>().ShouldBe(26);
        ulid.Node["properties"]!["subject"]!["maxLength"]!.GetValue<int>().ShouldBe(26);
        PayloadValidator.Validate(ulid, "null", isCommand: false).IsValid.ShouldBeTrue();
    }

    /// <summary>Rejects opaque converters that emit numbers for declared identifiers.</summary>
    [Theory]
    [InlineData(IdentifierKind.Ulid)]
    [InlineData(IdentifierKind.String)]
    public void NumericConverterCannotBecomeStringIdentifier(IdentifierKind kind)
    {
        JsonSerializerOptions options = TestOptions();
        JsonSerializer.Serialize(new NumericIdentifier(1), options).ShouldBe("1");
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(ConvertedNumericIdentifierCommand), options, kind, true));
        options.GetTypeInfo(typeof(PropertyConvertedNumericIdentifierCommand)).Properties.Single().CustomConverter.ShouldNotBeNull();
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(PropertyConvertedNumericIdentifierCommand), options, kind, true));
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(ConvertedNumericAggregateCommand), options, kind, true,
            new Dictionary<PropertyRole, string?> { [PropertyRole.AggregateId] = nameof(ConvertedNumericAggregateCommand.Source) }));
    }

    /// <summary>Rejects a newline after a ULID even though a dollar-anchored pattern alone accepts it.</summary>
    [Fact]
    public void UlidRequiresExactlyTwentySixCharacters()
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(IdentifierCommand), TestOptions(), IdentifierKind.Ulid, true);
        JsonNode item = schema.Node["properties"]!["ItemKey"]!;
        item["minLength"]!.GetValue<int>().ShouldBe(26);
        item["maxLength"]!.GetValue<int>().ShouldBe(26);
        PayloadValidator.Validate(schema, "{\"ItemKey\":\"01ARZ3NDEKTSV4RRFFQ69G5FAV\\n\"}", true)
            .Violations.Select(violation => violation.Path).ShouldContain("/ItemKey");
    }

    /// <summary>Advertised ULID schemas accept only canonical uppercase text for marked and typed identifiers.</summary>
    [Fact]
    public void UlidSchemaRejectsLowercaseMarkedAndTypedValues()
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(IdentifierCommand), TestOptions(), IdentifierKind.Ulid, true);
        JsonNode properties = schema.Node["properties"]!;
        properties["ItemKey"]!["pattern"]!.GetValue<string>().ShouldBe(SchemaDeriver.UlidPattern);
        properties["Tracking"]!["pattern"]!.GetValue<string>().ShouldBe(SchemaDeriver.UlidPattern);
        SchemaDeriver.UlidPattern.ShouldBe("^[0-7][0-9A-HJKMNP-TV-Z]{25}$");
        PayloadValidator.Validate(schema, "{\"ItemKey\":\"01ARZ3NDEKTSV4RRFFQ69G5FAV\",\"Tracking\":\"01ARZ3NDEKTSV4RRFFQ69G5FAV\"}", true)
            .IsValid.ShouldBeTrue();
        PayloadValidator.Validate(schema, "{\"ItemKey\":\"01arz3ndektsv4rrffq69g5fav\"}", true)
            .Violations.Select(violation => violation.Path).ShouldContain("/ItemKey");
        PayloadValidator.Validate(schema, "{\"Tracking\":\"01arz3ndektsv4rrffq69g5fav\"}", true)
            .Violations.Select(violation => violation.Path).ShouldContain("/Tracking");
    }

    /// <summary>Rejects unknown Module identifier kinds before exporting a schema.</summary>
    [Fact]
    public void UnknownIdentifierKindIsRejected()
    {
        Should.Throw<ArgumentOutOfRangeException>(() => SchemaDeriver.Derive(
            typeof(IdentifierCommand), TestOptions(), (IdentifierKind)99, true));
    }

    /// <summary>Tests exact role mapping, pointer escaping, and ordinary similar names.</summary>
    [Fact]
    public void MappedEnvelopeRolesAreOptionalReadOnlyAndEscaped()
    {
        DerivedSchema derived = SchemaDeriver.Derive(typeof(MixedCommand), TestOptions(), IdentifierKind.String, true,
            new Dictionary<PropertyRole, string?>
            {
                [PropertyRole.Tenant] = nameof(MixedCommand.Tenant),
                [PropertyRole.Correlation] = nameof(MixedCommand.Correlation),
                [PropertyRole.IdempotencyKey] = nameof(MixedCommand.IdempotencyKey),
                [PropertyRole.Actor] = nameof(MixedCommand.Actor),
            });
        PropertyBinding binding = derived.Bindings[PropertyRole.Tenant];
        binding.SerializedName.ShouldBe("tenant/~");
        binding.Pointer.ShouldBe("/tenant~1~0");
        JsonObject properties = (JsonObject)derived.Node["properties"]!;
        properties["tenant/~"]!["readOnly"]!.GetValue<bool>().ShouldBeTrue();
        properties["TenantId"]!["readOnly"].ShouldBeNull();
        foreach (string name in new[] { "Correlation", "IdempotencyKey", "Actor" })
        {
            properties[name]!["readOnly"]!.GetValue<bool>().ShouldBeTrue();
        }
        derived.Node["required"]!.ToJsonString().ShouldNotContain("tenant/~");
        PayloadValidator.Validate(derived, "{\"Name\":\"x\",\"Nested\":{\"Count\":1},\"Items\":[],\"Required\":\"r\",\"tenant/~\":4}", true).Violations.Select(violation => violation.Path).ShouldContain("/tenant~1~0");
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(MixedCommand), TestOptions(), IdentifierKind.String, true,
            new Dictionary<PropertyRole, string?> { [PropertyRole.Tenant] = nameof(MixedCommand.Derived) })).Category.ShouldBe("invalid_property_reference");
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(MixedCommand), TestOptions(), IdentifierKind.String, true,
            new Dictionary<PropertyRole, string?> { [PropertyRole.Tenant] = "tenant/~" }));
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(MixedCommand), TestOptions(), IdentifierKind.String, true,
            new Dictionary<PropertyRole, string?>
            {
                [PropertyRole.Tenant] = nameof(MixedCommand.Tenant),
                [PropertyRole.AggregateId] = nameof(MixedCommand.Tenant),
            })).Category.ShouldBe("tenant_is_aggregate_id");
    }

    /// <summary>Tests aggregate mapping independent of attributes and rejects numeric sources.</summary>
    [Theory]
    [InlineData(IdentifierKind.Ulid, true)]
    [InlineData(IdentifierKind.String, false)]
    public void AggregateMappingAloneControlsIdentifierKind(IdentifierKind kind, bool expectPattern)
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(AggregateOnlyCommand), TestOptions(), kind, true,
            new Dictionary<PropertyRole, string?> { [PropertyRole.AggregateId] = nameof(AggregateOnlyCommand.Source) });
        JsonObject properties = (JsonObject)schema.Node["properties"]!;
        (properties["Source"]!["pattern"] is not null).ShouldBe(expectPattern);
        properties["Source"]!["minLength"]!.GetValue<int>().ShouldBe(expectPattern ? 26 : 1);
        properties["Source"]!["readOnly"].ShouldBeNull();
        if (!expectPattern)
        {
            properties["Source"]!["maxLength"].ShouldBeNull();
            PayloadValidator.Validate(schema, "{\"Source\":\"\"}", true)
                .Violations.Select(violation => violation.Path).ShouldContain("/Source");
            PayloadValidator.Validate(schema, "{\"Source\":\" \"}", true).IsValid.ShouldBeTrue();
        }

        schema.Node["required"]!.AsArray().Select(name => name!.GetValue<string>()).ShouldContain("Source");
        properties["OtherId"]!["type"]!.ToJsonString().ShouldContain("integer");
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(AggregateOnlyCommand), TestOptions(), kind, true,
            new Dictionary<PropertyRole, string?> { [PropertyRole.AggregateId] = nameof(AggregateOnlyCommand.OtherId) }));
    }

    /// <summary>Allows a setter-only envelope role while aggregate sources still require a getter.</summary>
    [Fact]
    public void SetterOnlyEnvelopeRoleIsBindable()
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(SetterOnlyEnvelopeCommand), TestOptions(), IdentifierKind.String, true,
            new Dictionary<PropertyRole, string?> { [PropertyRole.Tenant] = nameof(SetterOnlyEnvelopeCommand.Tenant) });
        schema.Bindings[PropertyRole.Tenant].Pointer.ShouldBe("/tenant~1~0");
        schema.Node["properties"]!["tenant/~"]!["readOnly"]!.GetValue<bool>().ShouldBeTrue();
        schema.Node["properties"]!["tenant/~"]!["description"]!.GetValue<string>().ShouldBe("The tenant supplied by the envelope.");
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(SetterOnlyEnvelopeCommand), TestOptions(), IdentifierKind.String, true,
            new Dictionary<PropertyRole, string?> { [PropertyRole.AggregateId] = nameof(SetterOnlyEnvelopeCommand.Tenant) }));
    }

    /// <summary>Rejects an explicit blank role but permits an absent optional role.</summary>
    [Fact]
    public void BlankRoleNameIsInvalid()
    {
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(MixedCommand), TestOptions(), IdentifierKind.String, true,
            new Dictionary<PropertyRole, string?> { [PropertyRole.Tenant] = "  " }));
        DerivedSchema schema = SchemaDeriver.Derive(typeof(MixedCommand), TestOptions(), IdentifierKind.String, true,
            new Dictionary<PropertyRole, string?> { [PropertyRole.Tenant] = null });
        schema.Bindings.ShouldBeEmpty();
    }

    /// <summary>Rejects ordinary converter-backed fields while allowing a string-backed value object for an envelope role.</summary>
    [Fact]
    public void OrdinaryOpaqueMemberIsRejected()
    {
        ContractDeclarationException opaque = Should.Throw<ContractDeclarationException>(
            () => SchemaDeriver.Derive(typeof(OrdinaryOpaqueCommand), TestOptions(), IdentifierKind.String, true));
        opaque.Category.ShouldBe("invalid_schema");
        opaque.Message.ShouldContain("Opaque serialized member Value");
        DerivedSchema envelope = SchemaDeriver.Derive(typeof(OrdinaryOpaqueCommand), TestOptions(), IdentifierKind.Ulid, true,
            new Dictionary<PropertyRole, string?> { [PropertyRole.Tenant] = nameof(OrdinaryOpaqueCommand.Value) });
        envelope.Node["properties"]!["Value"]!["type"]!.GetValue<string>().ShouldBe("string");
        envelope.Node["properties"]!["Value"]!["pattern"].ShouldBeNull();
    }

    /// <summary>Accepts only string tenant and actor roles, and string or ULID correlation and idempotency roles.</summary>
    /// <param name="role">The envelope role.</param>
    /// <param name="member">The CLR member the role names.</param>
    /// <param name="valid">Whether the binding is valid.</param>
    [Theory]
    [InlineData(PropertyRole.Tenant, nameof(EnvelopeTypedCommand.Title), true)]
    [InlineData(PropertyRole.Tenant, nameof(EnvelopeTypedCommand.Count), false)]
    [InlineData(PropertyRole.Tenant, nameof(EnvelopeTypedCommand.Key), false)]
    [InlineData(PropertyRole.Actor, nameof(EnvelopeTypedCommand.Title), true)]
    [InlineData(PropertyRole.Actor, nameof(EnvelopeTypedCommand.Key), false)]
    [InlineData(PropertyRole.Actor, nameof(EnvelopeTypedCommand.OptionalKey), false)]
    [InlineData(PropertyRole.Correlation, nameof(EnvelopeTypedCommand.Title), true)]
    [InlineData(PropertyRole.Correlation, nameof(EnvelopeTypedCommand.Key), true)]
    [InlineData(PropertyRole.Correlation, nameof(EnvelopeTypedCommand.OptionalKey), true)]
    [InlineData(PropertyRole.Correlation, nameof(EnvelopeTypedCommand.Count), false)]
    [InlineData(PropertyRole.IdempotencyKey, nameof(EnvelopeTypedCommand.Key), true)]
    [InlineData(PropertyRole.IdempotencyKey, nameof(EnvelopeTypedCommand.OptionalKey), true)]
    [InlineData(PropertyRole.IdempotencyKey, nameof(EnvelopeTypedCommand.Count), false)]
    public void EnvelopeRolePropertyTypesAreChecked(PropertyRole role, string member, bool valid)
    {
        var roles = new Dictionary<PropertyRole, string?> { [role] = member };
        if (!valid)
        {
            Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(EnvelopeTypedCommand), TestOptions(), IdentifierKind.String, true, roles))
                .Message.ShouldContain("cannot bind member");
            return;
        }

        DerivedSchema schema = SchemaDeriver.Derive(typeof(EnvelopeTypedCommand), TestOptions(), IdentifierKind.String, true, roles);
        schema.Node["properties"]![member]!["readOnly"]!.GetValue<bool>().ShouldBeTrue();
        schema.Node["required"]!.ToJsonString().ShouldNotContain(member);
    }

    /// <summary>String-backed envelope values retain role-specific schemas.</summary>
    [Fact]
    public void ValueObjectEnvelopeRolesHaveStringSchemas()
    {
        var roles = new Dictionary<PropertyRole, string?>
        {
            [PropertyRole.Tenant] = "Tenant",
            [PropertyRole.Actor] = "Actor",
            [PropertyRole.Correlation] = "Correlation",
            [PropertyRole.IdempotencyKey] = "Idempotency",
        };
        DerivedSchema schema = SchemaDeriver.Derive(typeof(global::Catalog.Routing.Contracts.ComputedEnvelopeCommand),
            TestOptions(), IdentifierKind.Ulid, true, roles);
        foreach ((PropertyRole role, string? member) in roles)
        {
            JsonNode property = schema.Node["properties"]![member!]!;
            property["type"]!.ToJsonString().ShouldContain("string");
            property["readOnly"]!.GetValue<bool>().ShouldBeTrue();
            if (role is PropertyRole.Correlation or PropertyRole.IdempotencyKey)
            {
                property["pattern"]!.GetValue<string>().ShouldBe(SchemaDeriver.UlidPattern);
            }
            else
            {
                property["pattern"].ShouldBeNull();
            }
        }

        PayloadValidator.Validate(schema, "{\"ItemId\":\"item\",\"Tenant\":\"acme\",\"Actor\":\"operator-1\",\"Correlation\":\"bad\"}", true)
            .Violations.Select(violation => violation.Path).ShouldContain("/Correlation");
    }

    /// <summary>Envelope bindings accept property converters only when they preserve JSON string values.</summary>
    /// <param name="role">The declared envelope role.</param>
    [Theory]
    [InlineData(PropertyRole.Tenant)]
    [InlineData(PropertyRole.Actor)]
    [InlineData(PropertyRole.Correlation)]
    [InlineData(PropertyRole.IdempotencyKey)]
    public void ValueObjectEnvelopeConvertersMustPreserveStrings(PropertyRole role)
    {
        DerivedSchema valid = SchemaDeriver.Derive(typeof(PropertyConverterNullableCommand), TestOptions(), IdentifierKind.String, true,
            new Dictionary<PropertyRole, string?> { [role] = nameof(PropertyConverterNullableCommand.Value) });
        valid.Node["properties"]!["Value"]!["type"]!.ToJsonString().ShouldContain("string");
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(AlteredEnvelopeCommand), TestOptions(), IdentifierKind.String, true,
            new Dictionary<PropertyRole, string?> { [role] = nameof(AlteredEnvelopeCommand.Value) }))
            .Category.ShouldBe("invalid_property_reference");
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(PropertyConvertedNumericIdentifierCommand), TestOptions(), IdentifierKind.String, true,
            new Dictionary<PropertyRole, string?> { [role] = nameof(PropertyConvertedNumericIdentifierCommand.ItemId) }))
            .Category.ShouldBe("invalid_property_reference");
    }

    /// <summary>A shared converter-backed CLR type keeps payload identifier constraints separate from its envelope tenant.</summary>
    [Fact]
    public void SharedEnvelopeTypeDoesNotWeakenPayloadIdentifier()
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(SharedEnvelopeIdentifierCommand), TestOptions(), IdentifierKind.Ulid, true,
            new Dictionary<PropertyRole, string?> { [PropertyRole.Tenant] = nameof(SharedEnvelopeIdentifierCommand.Tenant) });
        PayloadValidator.Validate(schema, "{\"ItemId\":\"not-a-ulid\"}", true).IsValid.ShouldBeFalse();
        PayloadValidator.Validate(schema, "{\"ItemId\":\"01ARZ3NDEKTSV4RRFFQ69G5FAV\"}", true).IsValid.ShouldBeTrue();
    }

    /// <summary>A converter admitted for an envelope role never makes an ordinary payload member representable.</summary>
    /// <param name="payloadType">The direct, nested, collection, or dictionary use of the shared type.</param>
    [Theory]
    [InlineData(typeof(SharedEnvelopePayloadCommand<global::Catalog.Routing.Contracts.EnvelopeValue>))]
    [InlineData(typeof(SharedEnvelopePayloadCommand<global::Catalog.Routing.Contracts.EnvelopeValue[]>))]
    [InlineData(typeof(SharedEnvelopePayloadCommand<Dictionary<string, global::Catalog.Routing.Contracts.EnvelopeValue>>))]
    [InlineData(typeof(SharedEnvelopePayloadCommand<SharedEnvelopeIdentifierCommand>))]
    public void SharedEnvelopeTypeDoesNotAdmitOpaquePayload(Type payloadType)
    {
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(payloadType, TestOptions(), IdentifierKind.Ulid, true,
            new Dictionary<PropertyRole, string?> { [PropertyRole.Tenant] = "Tenant" }))
            .Category.ShouldBe("invalid_schema");
    }

    /// <summary>Strips envelope requirements and read-only marks only at the payload root.</summary>
    [Fact]
    public void EnvelopeRoleStrippingStaysAtRoot()
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(NestedEnvelopeCommand), TestOptions(), IdentifierKind.String, true,
            new Dictionary<PropertyRole, string?> { [PropertyRole.Tenant] = nameof(NestedEnvelopeCommand.Tenant) });
        JsonNode node = schema.Node;
        node["required"]!.ToJsonString().ShouldNotContain("Tenant");
        node["properties"]!["Tenant"]!["readOnly"]!.GetValue<bool>().ShouldBeTrue();
        JsonNode line = node["properties"]!["Lines"]!["items"]!;
        line["required"]!.ToJsonString().ShouldContain("Tenant");
        line["properties"]!["Tenant"]!["readOnly"].ShouldBeNull();
        PayloadValidator.Validate(schema, "{\"Tenant\":\"t\",\"Lines\":[{}]}", true)
            .Violations.Select(violation => violation.Path).ShouldContain("/Lines/0");
        PayloadValidator.Validate(schema, "{\"ByKey\":{\"a\":{}}}", true)
            .Violations.Select(violation => violation.Path).ShouldContain("/ByKey/a");
        PayloadValidator.Validate(schema, "{\"Lines\":[{\"Tenant\":\"x\"}]}", true).IsValid.ShouldBeTrue();
    }

    /// <summary>Applies the ULID string schema to CLR ULID elements of collections and dictionaries.</summary>
    [Fact]
    public void UlidElementsAreConstrained()
    {
        JsonSerializerOptions options = TestOptions();
        DerivedSchema schema = SchemaDeriver.Derive(typeof(UlidCollectionCommand), options, IdentifierKind.String, true);
        JsonNode properties = schema.Node["properties"]!;
        properties["Ids"]!["items"]!["pattern"]!.GetValue<string>().ShouldBe(SchemaDeriver.UlidPattern);
        properties["ByName"]!["additionalProperties"]!["pattern"]!.GetValue<string>().ShouldBe(SchemaDeriver.UlidPattern);
        properties["Optional"]!["items"]!["type"]!.ToJsonString().ShouldContain("null");
        string[] paths = PayloadValidator.Validate(schema, "{\"Ids\":[1,{},\"x\"],\"ByName\":{\"a\":2}}", true)
            .Violations.Select(violation => violation.Path).ToArray();
        foreach (string path in new[] { "/Ids/0", "/Ids/1", "/Ids/2", "/ByName/a" })
        {
            paths.ShouldContain(path);
        }
        const string good = "{\"Ids\":[\"01ARZ3NDEKTSV4RRFFQ69G5FAV\"],\"ByName\":{\"a\":\"01ARZ3NDEKTSV4RRFFQ69G5FAV\"},\"Optional\":[null,\"01ARZ3NDEKTSV4RRFFQ69G5FAV\"]}";
        PayloadValidator.Validate(schema, good, true).IsValid.ShouldBeTrue();
        JsonSerializer.Deserialize<UlidCollectionCommand>(good, options)!.Ids.Count.ShouldBe(1);
        const string lowercase = "01arz3ndektsv4rrffq69g5fav";
        PayloadValidator.Validate(schema, "{\"Ids\":[\"" + lowercase + "\"]}", true)
            .Violations.Select(violation => violation.Path).ShouldContain("/Ids/0");
        PayloadValidator.Validate(schema, "{\"ByName\":{\"a\":\"" + lowercase + "\"}}", true)
            .Violations.Select(violation => violation.Path).ShouldContain("/ByName/a");
        PayloadValidator.Validate(schema, "{\"Optional\":[\"" + lowercase + "\"]}", true)
            .Violations.Select(violation => violation.Path).ShouldContain("/Optional/0");
    }

    /// <summary>Rejects converter-backed collection and dictionary elements whose schema is unknown.</summary>
    [Fact]
    public void OpaqueElementsAreRejected()
    {
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(OpaqueCollectionCommand), TestOptions(), IdentifierKind.String, true))
            .Message.ShouldContain("Opaque element");
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(OpaqueDictionaryCommand), TestOptions(), IdentifierKind.String, true))
            .Message.ShouldContain("Opaque element");
    }

    /// <summary>Allows null and omission for optional declared identifiers, including converter-backed ones, while rejecting empty strings.</summary>
    /// <param name="kind">The Module identifier kind.</param>
    /// <param name="expectPattern">Whether the declared identifiers carry the ULID pattern.</param>
    [Theory]
    [InlineData(IdentifierKind.Ulid, true)]
    [InlineData(IdentifierKind.String, false)]
    public void NullableDeclaredIdentifiersAcceptNull(IdentifierKind kind, bool expectPattern)
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(NullableIdentifierCommand), TestOptions(), kind, true);
        JsonNode properties = schema.Node["properties"]!;
        foreach (string name in new[] { "Id", "Sid" })
        {
            properties[name]!["type"]!.ToJsonString().ShouldBe("[\"string\",\"null\"]");
            (properties[name]!["pattern"] is not null).ShouldBe(expectPattern);
            properties[name]!["minLength"]!.GetValue<int>().ShouldBe(expectPattern ? 26 : 1);
            if (!expectPattern)
            {
                properties[name]!["maxLength"].ShouldBeNull();
            }
        }

        properties["Id"]!["description"]!.GetValue<string>().ShouldBe("The optional identifier.");
        PayloadValidator.Validate(schema, "{}", true).IsValid.ShouldBeTrue();
        PayloadValidator.Validate(schema, "{\"Id\":null,\"Sid\":null}", true).IsValid.ShouldBeTrue();
        PayloadValidator.Validate(schema, "{\"Id\":\"01ARZ3NDEKTSV4RRFFQ69G5FAV\",\"Sid\":\"01ARZ3NDEKTSV4RRFFQ69G5FAV\"}", true).IsValid.ShouldBeTrue();
        PayloadValidator.Validate(schema, "{\"Id\":\"\"}", true).Violations.Select(violation => violation.Path).ShouldContain("/Id");
        PayloadValidator.Validate(schema, "{\"Sid\":\"\"}", true).Violations.Select(violation => violation.Path).ShouldContain("/Sid");
        if (!expectPattern)
        {
            PayloadValidator.Validate(schema, "{\"Id\":\" \",\"Sid\":\" \"}", true).IsValid.ShouldBeTrue();
        }

        PayloadValidator.Validate(schema, "{\"Id\":1}", true).Violations.Select(violation => violation.Path).ShouldContain("/Id");
    }

    /// <summary>Honors an identifier declaration inherited by an overriding property under both identifier kinds.</summary>
    /// <param name="kind">The Module identifier kind.</param>
    [Theory]
    [InlineData(IdentifierKind.Ulid)]
    [InlineData(IdentifierKind.String)]
    public void InheritedIdentifierDeclarationApplies(IdentifierKind kind)
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(OverridingIdentifierCommand), TestOptions(), kind, true);
        JsonNode key = schema.Node["properties"]!["Key"]!;
        if (kind == IdentifierKind.Ulid)
        {
            key["pattern"]!.GetValue<string>().ShouldBe(SchemaDeriver.UlidPattern);
            key["minLength"]!.GetValue<int>().ShouldBe(26);
            key["maxLength"]!.GetValue<int>().ShouldBe(26);
        }
        else
        {
            key["pattern"].ShouldBeNull();
            key["minLength"]!.GetValue<int>().ShouldBe(1);
            PayloadValidator.Validate(schema, "{\"Key\":\"\"}", true)
                .Violations.Select(violation => violation.Path).ShouldContain("/Key");
        }
    }

    /// <summary>Emits minLength: 1 on nested, collection, dictionary, and converter-backed String identifiers without changing unmarked or CLR ULID properties.</summary>
    /// <param name="isCommand">Whether the schema is derived for a Command or a Query.</param>
    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public void MarkedStringIdentifiersEnforceMinLengthAcrossNestedObjectsAndConverters(bool isCommand)
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(NestedStringIdentifierCommand), TestOptions(), IdentifierKind.String, isCommand);
        JsonObject properties = (JsonObject)schema.Node["properties"]!;
        properties["ItemId"]!["minLength"]!.GetValue<int>().ShouldBe(1);
        properties["ItemId"]!["pattern"].ShouldBeNull();
        properties["ConvertedId"]!["type"]!.ToJsonString().ShouldBe("[\"string\",\"null\"]");
        properties["ConvertedId"]!["minLength"]!.GetValue<int>().ShouldBe(1);
        properties["ConvertedId"]!["pattern"].ShouldBeNull();

        JsonObject nestedProps = (JsonObject)properties["Nested"]!["properties"]!;
        nestedProps["ReferenceId"]!["minLength"]!.GetValue<int>().ShouldBe(1);
        nestedProps["ReferenceId"]!["pattern"].ShouldBeNull();
        nestedProps["OptionalReferenceId"]!["type"]!.ToJsonString().ShouldBe("[\"string\",\"null\"]");
        nestedProps["OptionalReferenceId"]!["minLength"]!.GetValue<int>().ShouldBe(1);
        nestedProps["OptionalReferenceId"]!["pattern"].ShouldBeNull();
        nestedProps["UnmarkedId"]!["minLength"].ShouldBeNull();
        nestedProps["UnmarkedId"]!["pattern"].ShouldBeNull();
        nestedProps["NativeUlid"]!["pattern"]!.GetValue<string>().ShouldBe(SchemaDeriver.UlidPattern);
        nestedProps["NativeUlid"]!["minLength"]!.GetValue<int>().ShouldBe(26);
        nestedProps["NativeUlid"]!["maxLength"]!.GetValue<int>().ShouldBe(26);

        const string validUlid = "01ARZ3NDEKTSV4RRFFQ69G5FAV";
        string validPayload = $$"""
            {
              "ItemId": " ",
              "ConvertedId": null,
              "Nested": { "ReferenceId": "ref-1", "OptionalReferenceId": null, "UnmarkedId": "", "NativeUlid": "{{validUlid}}" },
              "Items": [ { "ReferenceId": " ", "UnmarkedId": "", "NativeUlid": "{{validUlid}}" } ],
              "ByKey": { "entry": { "ReferenceId": "ref-2", "OptionalReferenceId": " ", "UnmarkedId": "", "NativeUlid": "{{validUlid}}" } }
            }
            """;
        PayloadValidator.Validate(schema, validPayload, isCommand).IsValid.ShouldBeTrue();

        foreach ((string field, string badPayload, string expectedPointer) in new (string, string, string)[]
        {
            ("ItemId", """{"ItemId":"","Nested":{"ReferenceId":"r","NativeUlid":"01ARZ3NDEKTSV4RRFFQ69G5FAV"}}""", "/ItemId"),
            ("ConvertedId", """{"ItemId":"i","ConvertedId":"","Nested":{"ReferenceId":"r","NativeUlid":"01ARZ3NDEKTSV4RRFFQ69G5FAV"}}""", "/ConvertedId"),
            ("Nested.ReferenceId", """{"ItemId":"i","Nested":{"ReferenceId":"","NativeUlid":"01ARZ3NDEKTSV4RRFFQ69G5FAV"}}""", "/Nested/ReferenceId"),
            ("Nested.OptionalReferenceId", """{"ItemId":"i","Nested":{"ReferenceId":"r","OptionalReferenceId":"","NativeUlid":"01ARZ3NDEKTSV4RRFFQ69G5FAV"}}""", "/Nested/OptionalReferenceId"),
            ("Items[0].ReferenceId", """{"ItemId":"i","Nested":{"ReferenceId":"r","NativeUlid":"01ARZ3NDEKTSV4RRFFQ69G5FAV"},"Items":[{"ReferenceId":"","NativeUlid":"01ARZ3NDEKTSV4RRFFQ69G5FAV"}]}""", "/Items/0/ReferenceId"),
            ("Items[0].OptionalReferenceId", """{"ItemId":"i","Nested":{"ReferenceId":"r","NativeUlid":"01ARZ3NDEKTSV4RRFFQ69G5FAV"},"Items":[{"ReferenceId":"r","OptionalReferenceId":"","NativeUlid":"01ARZ3NDEKTSV4RRFFQ69G5FAV"}]}""", "/Items/0/OptionalReferenceId"),
            ("ByKey.entry.ReferenceId", """{"ItemId":"i","Nested":{"ReferenceId":"r","NativeUlid":"01ARZ3NDEKTSV4RRFFQ69G5FAV"},"ByKey":{"entry":{"ReferenceId":"","NativeUlid":"01ARZ3NDEKTSV4RRFFQ69G5FAV"}}}""", "/ByKey/entry/ReferenceId"),
            ("ByKey.entry.OptionalReferenceId", """{"ItemId":"i","Nested":{"ReferenceId":"r","NativeUlid":"01ARZ3NDEKTSV4RRFFQ69G5FAV"},"ByKey":{"entry":{"ReferenceId":"r","OptionalReferenceId":"","NativeUlid":"01ARZ3NDEKTSV4RRFFQ69G5FAV"}}}""", "/ByKey/entry/OptionalReferenceId"),
        })
        {
            PayloadValidationResult result = PayloadValidator.Validate(schema, badPayload, isCommand);
            result.IsValid.ShouldBeFalse(field);
            result.Violations.ShouldContain(violation => violation.Path == expectedPointer
                && violation.Message == "Value should be at least 1 characters", field);
        }

        DerivedSchema shared = SchemaDeriver.Derive(typeof(SharedEnvelopeIdentifierCommand), TestOptions(), IdentifierKind.String, isCommand,
            new Dictionary<PropertyRole, string?> { [PropertyRole.Tenant] = nameof(SharedEnvelopeIdentifierCommand.Tenant) });
        shared.Node["properties"]!["Tenant"]!["readOnly"]!.GetValue<bool>().ShouldBeTrue();
        shared.Node["properties"]!["Tenant"]!["minLength"].ShouldBeNull();
        shared.Node["properties"]!["Tenant"]!["pattern"].ShouldBeNull();
        shared.Node["properties"]!["ItemId"]!["readOnly"].ShouldBeNull();
        shared.Node["properties"]!["ItemId"]!["minLength"]!.GetValue<int>().ShouldBe(1);
        shared.Node["properties"]!["ItemId"]!["pattern"].ShouldBeNull();
        PayloadValidator.Validate(shared, "{\"ItemId\":\"\"}", isCommand)
            .Violations.ShouldContain(violation => violation.Path == "/ItemId");
        PayloadValidator.Validate(shared, "{\"ItemId\":\" \"}", isCommand).IsValid.ShouldBeTrue();
        PayloadValidator.Validate(shared, "{\"ItemId\":\"item-1\"}", isCommand).IsValid.ShouldBeTrue();
    }

    /// <summary>Marked String identifiers bound to any envelope role retain envelope-role schemas without payload minLength: 1.</summary>
    [Fact]
    public void MarkedStringIdentifiersBoundToEnvelopeRolesKeepEnvelopeSchema()
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(MarkedEnvelopeRolesCommand), TestOptions(), IdentifierKind.String, true,
            new Dictionary<PropertyRole, string?>
            {
                [PropertyRole.AggregateId] = nameof(MarkedEnvelopeRolesCommand.ItemId),
                [PropertyRole.Tenant] = nameof(MarkedEnvelopeRolesCommand.Tenant),
                [PropertyRole.Actor] = nameof(MarkedEnvelopeRolesCommand.Actor),
                [PropertyRole.Correlation] = nameof(MarkedEnvelopeRolesCommand.Correlation),
                [PropertyRole.IdempotencyKey] = nameof(MarkedEnvelopeRolesCommand.IdempotencyKey),
            });
        JsonObject properties = (JsonObject)schema.Node["properties"]!;
        properties["ItemId"]!["minLength"]!.GetValue<int>().ShouldBe(1);
        properties["ItemId"]!["pattern"].ShouldBeNull();
        properties["ItemId"]!["readOnly"].ShouldBeNull();
        foreach (string roleMember in new[] { "Tenant", "Actor", "Correlation", "IdempotencyKey" })
        {
            properties[roleMember]!["readOnly"]!.GetValue<bool>().ShouldBeTrue(roleMember);
            properties[roleMember]!["minLength"].ShouldBeNull(roleMember);
            properties[roleMember]!["pattern"].ShouldBeNull(roleMember);
            schema.Node["required"]!.ToJsonString().ShouldNotContain(roleMember);
        }

        DerivedSchema unmarked = SchemaDeriver.Derive(typeof(MixedCommand), TestOptions(), IdentifierKind.String, true);
        unmarked.Node["properties"]!["TenantId"]!["minLength"].ShouldBeNull();
        PayloadValidator.Validate(unmarked, "{\"Name\":\"x\",\"Nested\":{\"Count\":1},\"Items\":[],\"Required\":\"r\",\"Mode\":1,\"tenant/~\":\"tenant\",\"TenantId\":\"\"}", true)
            .IsValid.ShouldBeTrue();
    }

    /// <summary>Rejects a Command whose payload type does not serialize as a JSON object.</summary>
    [Fact]
    public void NonObjectCommandRootIsRejected()
    {
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(string), TestOptions(), IdentifierKind.String, true))
            .Message.ShouldContain("object serialization contract");
        SchemaDeriver.Derive(typeof(string), TestOptions(), IdentifierKind.String, false).Node["type"]!.ToJsonString().ShouldContain("string");
    }

    /// <summary>Rejects duplicate member names that the deserializer would silently resolve to the last value.</summary>
    [Fact]
    public void DuplicatePropertyNamesAreRejected()
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(AggregateOnlyCommand), TestOptions(), IdentifierKind.String, true);
        const string duplicate = "{\"Source\":\"a\",\"OtherId\":1,\"OtherId\":\"bad\"}";
        PayloadValidator.Validate(schema, duplicate, true).Violations.Single().Path.ShouldBe("/");
        PayloadValidationResult parsed = PayloadValidator.Validate(schema, JsonDocument.Parse(duplicate).RootElement, true);
        parsed.Violations.Single().Path.ShouldBe("/");
        parsed.Violations.Single().Message.ShouldContain("/OtherId");
        DerivedSchema mixed = SchemaDeriver.Derive(typeof(MixedCommand), TestOptions(), IdentifierKind.String, true);
        const string nested = "{\"Name\":\"x\",\"Nested\":{\"Count\":1,\"Count\":2},\"Items\":[],\"Required\":\"r\",\"tenant/~\":\"t\"}";
        PayloadValidator.Validate(mixed, JsonDocument.Parse(nested).RootElement, true)
            .Violations.Single().Message.ShouldContain("/Nested/Count");
        const string inArray = "{\"Name\":\"x\",\"Nested\":{\"Count\":1},\"Items\":[{\"Count\":1,\"Count\":2}],\"Required\":\"r\",\"tenant/~\":\"t\"}";
        PayloadViolation arrayDuplicate = PayloadValidator.Validate(mixed, JsonDocument.Parse(inArray).RootElement, true).Violations.Single();
        arrayDuplicate.Path.ShouldBe("/");
        arrayDuplicate.Message.ShouldContain("/Items/0/Count");
    }

    /// <summary>Reports invalid UTF-16 text such as a lone surrogate at the root instead of throwing.</summary>
    [Fact]
    public void LoneSurrogateIsReportedAtRoot()
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(AggregateOnlyCommand), TestOptions(), IdentifierKind.String, true);
        PayloadValidator.Validate(schema, "{\"Source\":\"\uD800\"}", true).Violations.Single().Path.ShouldBe("/");
    }

    /// <summary>Treats a property-level converter on a nullable value type as opaque rather than as the underlying object shape.</summary>
    [Fact]
    public void NullablePropertyLevelConverterIsOpaque()
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(PropertyConverterNullableIdentifierCommand), McpCliJson.Payload, IdentifierKind.Ulid, true);
        JsonNode id = schema.Node["properties"]!["Id"]!;
        id["type"]!.ToJsonString().ShouldBe("[\"string\",\"null\"]");
        id["pattern"]!.GetValue<string>().ShouldBe(SchemaDeriver.UlidPattern);
        id["properties"].ShouldBeNull();
        PayloadValidator.Validate(schema, "{\"Id\":null}", true).IsValid.ShouldBeTrue();
        PayloadValidator.Validate(schema, "{\"Id\":\"01ARZ3NDEKTSV4RRFFQ69G5FAV\"}", true).IsValid.ShouldBeTrue();
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(PropertyConverterNullableCommand), McpCliJson.Payload, IdentifierKind.String, true))
            .Message.ShouldContain("Opaque serialized member");
    }

    /// <summary>Keeps a System.Text.Json property-level converter's exported shape instead of treating it as opaque.</summary>
    [Fact]
    public void BuiltInPropertyConverterIsNotOpaque()
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(BuiltInConverterCommand), McpCliJson.Payload, IdentifierKind.String, true);
        schema.Node["properties"]!["Mode"]!["enum"]!.ToJsonString().ShouldBe("[\"Pending\",\"Complete\"]");
        PayloadValidator.Validate(schema, "{\"Mode\":\"Complete\"}", true).IsValid.ShouldBeTrue();
    }

    /// <summary>Probes a declared identifier whose property-level converter is a factory.</summary>
    [Fact]
    public void FactoryConverterIdentifierIsProbed()
    {
        McpCliJson.Payload.GetTypeInfo(typeof(FactoryIdentifierCommand)).Properties.Single().CustomConverter
            .ShouldBeOfType<FactoryIdentifierConverterFactory>();
        DerivedSchema schema = SchemaDeriver.Derive(typeof(FactoryIdentifierCommand), McpCliJson.Payload, IdentifierKind.Ulid, true);
        JsonNode id = schema.Node["properties"]!["Id"]!;
        id["type"]!.GetValue<string>().ShouldBe("string");
        id["pattern"]!.GetValue<string>().ShouldBe(SchemaDeriver.UlidPattern);
        PayloadValidator.Validate(schema, "{\"Id\":\"01ARZ3NDEKTSV4RRFFQ69G5FAV\"}", true).IsValid.ShouldBeTrue();
    }

    /// <summary>Keeps getter-only members that deserialization populates in place at property or type level.</summary>
    [Fact]
    public void PopulatedGetterOnlyMembersRemainInput()
    {
        DerivedSchema property = SchemaDeriver.Derive(typeof(PopulatedCollectionCommand), McpCliJson.Payload, IdentifierKind.String, true);
        property.Node["properties"]!["Tags"]!["type"]!.ToJsonString().ShouldContain("array");
        PayloadValidator.Validate(property, "{\"Tags\":[\"a\"]}", true).IsValid.ShouldBeTrue();
        JsonSerializer.Deserialize<PopulatedCollectionCommand>("{\"Tags\":[\"a\"]}", McpCliJson.Payload)!.Tags.ShouldBe(["a"]);
        DerivedSchema type = SchemaDeriver.Derive(typeof(PopulatedTypeCommand), McpCliJson.Payload, IdentifierKind.String, true);
        PayloadValidator.Validate(type, "{\"Lines\":[\"b\"]}", true).IsValid.ShouldBeTrue();
        JsonSerializer.Deserialize<PopulatedTypeCommand>("{\"Lines\":[\"b\"]}", McpCliJson.Payload)!.Lines.ShouldBe(["b"]);
    }

    /// <summary>Accepts offset-free time-of-day values that TimeOnly deserialization reads.</summary>
    [Fact]
    public void TimeOnlyAcceptsTimeWithoutOffset()
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(TimeOnlyCommand), McpCliJson.Payload, IdentifierKind.String, true);
        schema.Node["properties"]!["At"]!["format"].ShouldBeNull();
        schema.Node["properties"]!["Maybe"]!["format"].ShouldBeNull();
        const string payload = "{\"At\":\"14:30:00\",\"Maybe\":\"14:30:00\"}";
        PayloadValidator.Validate(schema, payload, true).IsValid.ShouldBeTrue();
        JsonSerializer.Deserialize<TimeOnlyCommand>(payload, McpCliJson.Payload)!.At.ShouldBe(new TimeOnly(14, 30));
    }

    /// <summary>Reads a description declared on a positional record parameter.</summary>
    [Fact]
    public void PositionalParameterDescriptionIsUsed()
    {
        SchemaDeriver.Derive(typeof(PositionalDescriptionCommand), McpCliJson.Payload, IdentifierKind.String, true)
            .Node["properties"]!["Title"]!["description"]!.GetValue<string>().ShouldBe("The positional title.");
    }

    /// <summary>Permits a non-object Query root when every declared role name is absent.</summary>
    [Fact]
    public void AbsentRolesDoNotRequireObjectQueryRoot()
    {
        SchemaDeriver.Derive(typeof(string), TestOptions(), IdentifierKind.String, false,
            new Dictionary<PropertyRole, string?> { [PropertyRole.Tenant] = null }).Bindings.ShouldBeEmpty();
    }

    /// <summary>Keeps a get-only extension-data member visible so it is rejected rather than silently dropped.</summary>
    [Fact]
    public void GetOnlyExtensionDataIsRejected()
    {
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(GetOnlyExtensionDataCommand), McpCliJson.Payload, IdentifierKind.String, true))
            .Message.ShouldContain("extension data");
    }

    /// <summary>Rejects provider types without a readable static JsonSerializerOptions Options value.</summary>
    /// <param name="optionsType">The emitted Options property type, or null to omit it.</param>
    /// <param name="expected">The expected message fragment.</param>
    [Theory]
    [InlineData(null, "must expose public static JsonSerializerOptions Options")]
    [InlineData(typeof(string), "must expose public static JsonSerializerOptions Options")]
    [InlineData(typeof(JsonSerializerOptions), "returned null")]
    public void InvalidProviderShapesCannotYieldOptions(Type? optionsType, string expected)
    {
        Type provider = DynamicProviderFactory.Emit(optionsType);
        ContractDeclarationException exception = Should.Throw<ContractDeclarationException>(() => McpCliJson.ForModule(provider.Assembly,
            new HexalithModuleAttribute("invalid", "Invalid provider.", IdentifierKind.String)
            {
                SerializerOptionsProvider = provider,
            }));
        exception.Category.ShouldBe("invalid_serializer_options_provider");
        exception.Message.ShouldContain(expected);
    }

    /// <summary>A provider whose Options getter throws becomes a coded provider failure that keeps the cause.</summary>
    [Fact]
    public void ThrowingProviderGetterIsACodedProviderFailure()
    {
        Type provider = DynamicProviderFactory.EmitThrowing();
        ContractDeclarationException exception = Should.Throw<ContractDeclarationException>(() => McpCliJson.ForModule(provider.Assembly,
            new HexalithModuleAttribute("throwing", "Throwing provider.", IdentifierKind.String)
            {
                SerializerOptionsProvider = provider,
            }));
        exception.Category.ShouldBe("invalid_serializer_options_provider");
        exception.Message.ShouldContain("Provider.Options threw InvalidOperationException");
        exception.InnerException.ShouldBeOfType<InvalidOperationException>();
    }

    /// <summary>A provider whose static constructor throws reports the initializer's own cause, not the type-initialization wrapper.</summary>
    [Fact]
    public void ThrowingProviderInitializerReportsTheRealCause()
    {
        Type provider = DynamicProviderFactory.EmitThrowingInitializer();
        ContractDeclarationException exception = Should.Throw<ContractDeclarationException>(() => McpCliJson.ForModule(provider.Assembly,
            new HexalithModuleAttribute("initializer", "Throwing initializer provider.", IdentifierKind.String)
            {
                SerializerOptionsProvider = provider,
            }));
        exception.Category.ShouldBe("invalid_serializer_options_provider");
        exception.Message.ShouldContain("threw InvalidOperationException: Initializer failure.");
        exception.InnerException.ShouldBeOfType<InvalidOperationException>();
    }

    /// <summary>Rejects an unconstrained schema for a converter-backed Query root.</summary>
    [Fact]
    public void OpaqueQueryRootIsRejected()
    {
        JsonSerializer.Serialize(new OpaqueQueryPayload("value"), TestOptions()).ShouldBe("\"value\"");
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(OpaqueQueryPayload), TestOptions(), IdentifierKind.String, false))
            .Message.ShouldContain("Opaque payload root");
    }

    /// <summary>Rejects extension-data contracts at the root and inside nested values.</summary>
    [Fact]
    public void ExtensionDataIsRejectedAtEveryDepth()
    {
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(ExtensionDataCommand), TestOptions(), IdentifierKind.String, true))
            .Message.ShouldContain("extension data");
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(ExtensionContainerCommand), TestOptions(), IdentifierKind.String, true))
            .Message.ShouldContain("extension data");
    }

    /// <summary>Rejects polymorphic contracts at the root and inside nested values.</summary>
    [Fact]
    public void PolymorphismIsRejectedAtEveryDepth()
    {
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(PolymorphicBase), TestOptions(), IdentifierKind.String, true))
            .Message.ShouldContain("Polymorphic");
        Should.Throw<ContractDeclarationException>(() => SchemaDeriver.Derive(typeof(PolymorphicContainerCommand), TestOptions(), IdentifierKind.String, true))
            .Message.ShouldContain("Polymorphic");
    }

    /// <summary>Verifies canonical enum deserialization accepts only named values.</summary>
    [Fact]
    public void CanonicalEnumConverterRejectsIntegerInput()
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(EnumOnlyCommand), McpCliJson.Payload, IdentifierKind.String, true);
        PayloadValidator.Validate(schema, "{\"Mode\":1}", true).Violations.Select(violation => violation.Path).ShouldContain("/Mode");
        Should.Throw<JsonException>(() => JsonSerializer.Deserialize<EnumOnlyCommand>("{\"Mode\":1}", McpCliJson.Payload));
        JsonSerializer.Deserialize<EnumOnlyCommand>("{\"Mode\":\"Complete\"}", McpCliJson.Payload)!.Mode.ShouldBe(StatusValue.Complete);
    }

    /// <summary>Tests invalid provider declarations and schema snapshot isolation.</summary>
    [Fact]
    public void InvalidProviderCannotYieldOptionsAndSchemaSnapshotStaysConsistent()
    {
        Should.Throw<ContractDeclarationException>(() => McpCliJson.ForModule(typeof(string).Assembly,
            new HexalithModuleAttribute("invalid", "Invalid provider.", IdentifierKind.String)
            {
                SerializerOptionsProvider = typeof(FixtureSerializerOptions),
            }));
        DerivedSchema schema = SchemaDeriver.Derive(typeof(AggregateOnlyCommand), TestOptions(), IdentifierKind.String, true);
        ((JsonObject)schema.Node)["additionalProperties"] = true;
        PayloadValidator.Validate(schema, "{\"Source\":\"x\",\"Unknown\":1}", true).IsValid.ShouldBeFalse();
        schema.Node["additionalProperties"]!.GetValue<bool>().ShouldBeFalse();
    }

    /// <summary>Tests that one stored schema validates examples and payloads with all locations.</summary>
    [Fact]
    public void SharedSchemaReportsAllViolationsAndMalformedRoot()
    {
        DerivedSchema schema = SchemaDeriver.Derive(typeof(RenameItemCommand),
            McpCliJson.ForModule(typeof(RenameItemCommand).Assembly,
                typeof(RenameItemCommand).Assembly.GetCustomAttributes(typeof(HexalithModuleAttribute), false).Cast<HexalithModuleAttribute>().Single()),
            IdentifierKind.Ulid, true);
        schema.Node["properties"]!["ItemId"]!["description"]!.GetValue<string>().ShouldBe("The ULID of the item to rename.");
        schema.Node["properties"]!["ItemId"]!["type"]!.GetValue<string>().ShouldBe("string");
        PayloadValidator.Validate(schema, "{\"ItemId\":null,\"Title\":\"x\"}", true)
            .Violations.Select(violation => violation.Path).ShouldContain("/ItemId");
        string good = "{\"ItemId\":\"01ARZ3NDEKTSV4RRFFQ69G5FAV\",\"Title\":\"New\"}";
        PayloadValidator.Validate(schema, good, true).IsValid.ShouldBeTrue();
        string bad = "{\"ItemId\":\"bad\",\"Title\":4,\"Extra\":1}";
        PayloadValidationResult example = PayloadValidator.Validate(schema, bad, true);
        PayloadValidationResult payload = PayloadValidator.Validate(schema, JsonDocument.Parse(bad).RootElement, true);
        example.IsValid.ShouldBeFalse();
        example.Violations.Select(violation => violation.Path).ShouldBe(payload.Violations.Select(violation => violation.Path));
        example.Violations.Select(violation => violation.Path).ShouldContain("/ItemId");
        example.Violations.Select(violation => violation.Path).ShouldContain("/Title");
        example.Violations.Select(violation => violation.Path).ShouldContain("/Extra");
        PayloadValidator.Validate(schema, "{", true).Violations.Single().Path.ShouldBe("/");
        PayloadValidator.Validate(schema, "null", true).Violations.Single().Path.ShouldBe("/");
        PayloadValidator.Validate(schema, "{\"ItemId\":\"01ARZ3NDEKTSV4RRFFQ69G5FAV\"}", true)
            .Violations.ShouldContain(violation => violation.Path == "/" && violation.Message.Contains("Title", StringComparison.Ordinal));
        PayloadValidator.Validate(schema, default(JsonElement), false).Violations.Single().Path.ShouldBe("/");
    }

    /// <summary>An invalid schema evaluation without keyword errors still refuses the payload.</summary>
    [Fact]
    public void InvalidSchemaEvaluationWithoutErrorsReportsRootViolation()
    {
        var dialect = new Uri("https://example.test/mcpcli/diagnostic-free");
        var keyword = new SilentFailureKeyword();
        DialectRegistry.Global.Register(Dialect.Draft202012.With([keyword], id: dialect));
        try
        {
            var schema = new DerivedSchema(new JsonObject { ["$schema"] = dialect.AbsoluteUri, [keyword.Name] = true },
                new Dictionary<PropertyRole, PropertyBinding>());

            PayloadValidationResult result = PayloadValidator.Validate(schema, "{}", isCommand: true);

            result.IsValid.ShouldBeFalse();
            result.Violations.Single().ShouldBe(new PayloadViolation("/", "The payload does not match the operation schema."));
        }
        finally
        {
            DialectRegistry.Global.Unregister(dialect);
        }
    }

    private static JsonSerializerOptions TestOptions() => McpCliJson.ForModule(
        typeof(SchemaTests).Assembly,
        new HexalithModuleAttribute("test", "Test module.", IdentifierKind.Ulid)
        {
            SerializerOptionsProvider = typeof(FixtureSerializerOptions),
        });
}
