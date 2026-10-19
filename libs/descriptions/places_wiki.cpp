#include "descriptions/places_wiki.hpp"

#include "platform/platform.hpp"

#include "coding/read_write_utils.hpp"
#include "coding/reader.hpp"
#include "coding/varint.hpp"
#include "coding/zlib.hpp"

#include "base/logging.hpp"

#include <iterator>

namespace descriptions
{
namespace
{
std::string_view constexpr kFileName = "places_wiki.bin";
uint32_t constexpr kVersion = 1;
}  // namespace

PlacesWiki::PlacesWiki(Reader const & reader)
{
  std::call_once(m_loaded, [&] { Load(reader); });
}

std::string PlacesWiki::GetDescription(std::string_view wikipediaTag)
{
  if (wikipediaTag.empty())
    return {};

  std::call_once(m_loaded, [this]
  {
    try
    {
      Load(*GetPlatform().GetReader(std::string{kFileName}));
    }
    catch (RootException const & e)
    {
      LOG(LWARNING, ("Can't load", kFileName, e.Msg()));
    }
  });

  auto const it = m_keyToEntry.find(std::string{wikipediaTag});
  if (it == m_keyToEntry.end())
    return {};

  std::string html;
  coding::ZLib::Inflate const inflate(coding::ZLib::Inflate::Format::ZLib);
  CHECK(inflate(m_entries[it->second], std::back_inserter(html)), (wikipediaTag));
  return html;
}

void PlacesWiki::Load(Reader const & reader)
{
  NonOwningReaderSource src(reader);
  CHECK_EQUAL(ReadVarUint<uint32_t>(src), kVersion, (kFileName));

  m_entries.resize(ReadVarUint<uint32_t>(src));
  for (auto & entry : m_entries)
    rw::Read(src, entry);

  auto const keysCount = ReadVarUint<uint32_t>(src);
  m_keyToEntry.reserve(keysCount);
  for (uint32_t i = 0; i < keysCount; ++i)
  {
    std::string key;
    rw::Read(src, key);
    auto const entry = ReadVarUint<uint32_t>(src);
    CHECK_LESS(entry, m_entries.size(), (key));
    m_keyToEntry.emplace(std::move(key), entry);
  }
}
}  // namespace descriptions
