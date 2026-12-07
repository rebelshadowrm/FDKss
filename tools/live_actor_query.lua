-- Generated substitutions are validated data and predicate expressions.
local KIND=__FDK_QUERY_KIND__
local HASHES=__FDK_QUERY_HASHES__
local KNOWN=__FDK_QUERY_CLASSES__
local LIMIT=__FDK_QUERY_LIMIT__
if fdk.call('game.build_sha256')~=__FDK_QUERY_BUILD__ then error('Copied query build differs') end
local caps=fdk.call('game.capabilities')
if type(caps)~='string' or not caps:find(__FDK_QUERY_CAP_PATTERN__) then error('Copied query capability unavailable') end
local function fields(t,wanted)
    assert(type(t)=='table' and getmetatable(t)==nil,'Copied query expects plain tables')
    local allowed={};for _,k in ipairs(wanted) do allowed[k]=true end
    local n=0
    for k in pairs(t) do n=n+1;assert(n<=#wanted and allowed[k],'Unexpected copied field') end
    assert(n==#wanted,'Missing copied field')
end
local function array(t,n)
    assert(type(t)=='table' and getmetatable(t)==nil,'Copied query expects an array')
    local seen=0
    for k in pairs(t) do
        seen=seen+1;assert(seen<=n and math.type(k)=='integer' and k>=1 and k<=n,'Copied array bounds differ')
    end
    assert(seen==n,'Copied array length differs')
end
local function uint(v,maximum)
    assert(math.type(v)=='integer' and v>=0 and v<=maximum,'Copied integer outside bounds')
end
local function rawhex(s)
    assert(type(s)=='string' and #s<=62 and #s%2==0 and s:match('^[0-9a-f]*$'),'Invalid stored hex bytes')
    for n=1,#s,2 do assert(s:sub(n,n+1)~='00','Stored string contains NUL') end
end
__FDK_QUERY_FLOAT_WIRE__
local function hex(s)
    local out={};for n=1,#s do out[n]=string.format('%02x',s:byte(n)) end
    return table.concat(out)
end
local function contains(s,needle)
    for n=1,#s-#needle+1,2 do if s:sub(n,n+#needle-1)==needle then return true end end
    return false
end
local function matches(r)
    return __FDK_QUERY_PREDICATE__
end
local function validate_row(r)
    if KIND=='metadata' then
        fields(r,{'class_name','update_flags','strings'});array(r.strings,#HASHES)
        uint(r.update_flags,4294967295)
        for n,hashed in ipairs(HASHES) do
            local v=r.strings[n]
            fields(v,hashed and {'hex','hash'} or {'hex'});rawhex(v.hex)
            if hashed then uint(v.hash,4294967295) end
        end
    elseif KIND=='records' then
        fields(r,{'class_name','name_hex','name_hash','update_flags'})
        rawhex(r.name_hex);uint(r.name_hash,4294967295);uint(r.update_flags,4294967295)
    else
        fields(r,{'class_name','translation','rotation_xyzw'})
        array(r.translation,3);array(r.rotation_xyzw,4)
        for _,v in ipairs(r.translation) do float32_word(v) end
        for _,v in ipairs(r.rotation_xyzw) do float32_word(v) end
    end
    assert(type(r.class_name)=='string' and KNOWN[r.class_name],'Copied class differs from pinned inventory')
end
local function encode_row(n,r)
    if KIND=='metadata' then
        local parts={}
        for i,v in ipairs(r.strings) do parts[i]=string.format('[%q,%s]',v.hex,v.hash==nil and 'null' or string.format('%d',v.hash)) end
        return string.format('[%d,%q,%d,[%s]]',n,r.class_name,r.update_flags,table.concat(parts,','))
    elseif KIND=='records' then
        return string.format('[%d,%q,%q,%d,%d]',n,r.class_name,r.name_hex,r.name_hash,r.update_flags)
    end
    local t,q=r.translation,r.rotation_xyzw
    return string.format('[%d,%q,%q]',n,r.class_name,hex(pack_pose(t,q)))
end
local s=fdk.__FDK_QUERY_FUNCTION__()
local body='{"available":false,"source_count":null,"scene_count":null,"matched_count":null,"records":[],"atomic":false}'
if s then
    fields(s,KIND=='metadata' and {'actor_count','scene_count','actors','atomic','string_hashes'} or {'actor_count','scene_count','actors','atomic'})
    uint(s.actor_count,4096);uint(s.scene_count,128);assert(s.scene_count>=1 and s.atomic==false,'Copied context bounds differ')
    array(s.actors,s.actor_count)
    if KIND=='metadata' then
        array(s.string_hashes,#HASHES)
        for n,v in ipairs(HASHES) do assert(s.string_hashes[n]==v,'Copied hash layout differs') end
    end
    local rows,count={},0
    for n,r in ipairs(s.actors) do
        validate_row(r)
        if matches(r) then
            count=count+1
            if #rows<LIMIT then rows[#rows+1]=encode_row(n,r) end
        end
    end
    body=string.format('{"available":true,"source_count":%d,"scene_count":%d,"matched_count":%d,"records":[%s],"atomic":false}',s.actor_count,s.scene_count,count,table.concat(rows,','))
end
local function observation()
    __FDK_QUERY_STATUS__
end
local result='{"status":'..observation()..',"projection":'..body..'}'
assert(#result<=12288,'Copied query reply exceeds bounded console size')
return result
