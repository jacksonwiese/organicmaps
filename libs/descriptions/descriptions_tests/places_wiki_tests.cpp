#include "testing/testing.hpp"

#include "descriptions/places_wiki.hpp"

#include "coding/read_write_utils.hpp"
#include "coding/reader.hpp"
#include "coding/varint.hpp"
#include "coding/writer.hpp"
#include "coding/zlib.hpp"

#include <iterator>
#include <string>
#include <utility>
#include <vector>

namespace places_wiki_tests
{
using descriptions::PlacesWiki;

// Same layout as tools/python/places_wiki.py writes.
std::vector<uint8_t> MakeFile(std::vector<std::string> const & htmls,
                              std::vector<std::pair<std::string, uint32_t>> const & keys)
{
  std::vector<uint8_t> buffer;
  MemWriter<decltype(buffer)> writer(buffer);
  WriteVarUint(writer, uint32_t{1});

  WriteVarUint(writer, static_cast<uint32_t>(htmls.size()));
  coding::ZLib::Deflate const deflate(coding::ZLib::Deflate::Format::ZLib,
                                      coding::ZLib::Deflate::Level::BestCompression);
  for (auto const & html : htmls)
  {
    std::string compressed;
    TEST(deflate(html, std::back_inserter(compressed)), ());
    rw::Write(writer, compressed);
  }

  WriteVarUint(writer, static_cast<uint32_t>(keys.size()));
  for (auto const & [key, entry] : keys)
  {
    rw::Write(writer, key);
    WriteVarUint(writer, entry);
  }
  return buffer;
}

UNIT_TEST(PlacesWiki_GetDescription)
{
  std::string const guatemala = "<p><b>Guatemala City</b> is the capital of Guatemala.</p>";
  std::string const lima = "<p><b>Lima</b> is the capital of Peru.</p>";
  auto const buffer =
      MakeFile({guatemala, lima}, {{"en:Guatemala City", 0}, {"es:Ciudad de Guatemala", 0}, {"en:Lima", 1}});

  PlacesWiki wiki(MemReader(buffer.data(), buffer.size()));
  TEST_EQUAL(wiki.GetDescription("en:Guatemala City"), guatemala, ());
  TEST_EQUAL(wiki.GetDescription("es:Ciudad de Guatemala"), guatemala, ());
  TEST_EQUAL(wiki.GetDescription("en:Lima"), lima, ());
  TEST_EQUAL(wiki.GetDescription("es:Lima"), "", ());
  TEST_EQUAL(wiki.GetDescription(""), "", ());
}

UNIT_TEST(PlacesWiki_Empty)
{
  auto const buffer = MakeFile({}, {});
  PlacesWiki wiki(MemReader(buffer.data(), buffer.size()));
  TEST_EQUAL(wiki.GetDescription("en:Guatemala City"), "", ());
}
}  // namespace places_wiki_tests
